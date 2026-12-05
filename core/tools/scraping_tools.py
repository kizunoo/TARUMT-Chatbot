import os
import re
import urllib.parse
import requests
import logging
from bs4 import BeautifulSoup
from langchain_core.tools import tool

logger = logging.getLogger("scraping_tools")

def scrape_via_scraperapi(target_url: str) -> str:
    """
    Routes the target URL through ScraperAPI's residential proxy network,
    then extracts and returns clean text via BeautifulSoup.
    Falls back gracefully with a string error message on any failure.
    """
    api_key = os.getenv("SCRAPER_API_KEY", "").strip()
    if not api_key:
        return "Error: SCRAPER_API_KEY is missing from environment variables."

    encoded_url = urllib.parse.quote(target_url, safe="")
    scraper_url = (
        f"http://api.scraperapi.com"
        f"?api_key={api_key}"
        f"&url={encoded_url}"
        f"&render=false"
    )

    try:
        response = requests.get(scraper_url, timeout=15)
        if response.status_code != 200:
            return f"ScraperAPI returned status code: {response.status_code} for {target_url}"

        try:
            from bs4 import BeautifulSoup
            soup = BeautifulSoup(response.text, "html.parser")
            for tag in soup(["script", "style", "noscript", "header", "footer", "nav"]):
                tag.decompose()
            text = soup.get_text(separator="\n", strip=True)
            text = re.sub(r"\n{3,}", "\n\n", text)
            if len(text) > 2000:
                text = text[:2000] + "... [Context truncated programmatically for token optimization]"
            return text
        except ImportError:
            fallback = response.text
            if len(fallback) > 2000:
                fallback = fallback[:2000] + "... [Context truncated programmatically for token optimization]"
            return fallback

    except Exception as e:
        return f"ScraperAPI connection failed for {target_url}: {str(e)}"

def scrape_direct(target_url: str, timeout: int = 15) -> str:
    """
    Fetches a URL directly (no proxy) using requests + BeautifulSoup.
    Use this for external domains (mpm.edu.my, etc.) that time out through
    ScraperAPI. Returns cleaned text or an error string.
    """
    headers = {
        "User-Agent": (
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
            "AppleWebKit/537.36 (KHTML, like Gecko) "
            "Chrome/124.0 Safari/537.36"
        )
    }
    try:
        resp = requests.get(target_url, headers=headers, timeout=timeout,
                            verify=False, allow_redirects=True)
        if resp.status_code != 200:
            return f"Direct fetch returned HTTP {resp.status_code} for {target_url}"
        soup = BeautifulSoup(resp.text, "html.parser")
        for tag in soup(["script", "style", "noscript", "header", "footer", "nav"]):
            tag.decompose()
        text = soup.get_text(separator="\n", strip=True)
        text = re.sub(r"\n{3,}", "\n\n", text)
        if len(text) > 2000:
            text = text[:2000] + "... [Context truncated programmatically for token optimization]"
        return text
    except Exception as e:
        return f"Direct fetch failed for {target_url}: {str(e)}"


@tool
def get_muet_examination_details() -> str:
    """
    Fetches live MUET (Malaysian University English Test) examination details from
    the TAR UMT and MPM official portals. Returns registration timelines,
    examination fee schedules, MUET band requirements, and structural changes.
    """
    results = []

    # ScraperAPI consistently times out on the MUET page — use direct fetch instead
    tarc_text = scrape_direct("https://www.tarc.edu.my/examinations/a/muet/", timeout=12)
    if tarc_text.startswith("Direct fetch failed") or tarc_text.startswith("Direct fetch returned HTTP"):
        # Last resort: try through ScraperAPI
        tarc_text = scrape_via_scraperapi("https://www.tarc.edu.my/examinations/a/muet/")
    if tarc_text.startswith("Error:") or tarc_text.startswith("Direct fetch failed"):
        results.append(f"[TAR UMT MUET Page] {tarc_text}")
    else:
        results.append(f"[TAR UMT MUET Page]\n{tarc_text}")

    # Try the dedicated MUET portal first, then fall back to main MPM site
    for mpm_url in ["https://muet.mpm.edu.my", "https://www.mpm.edu.my/en/muet", "https://www.mpm.edu.my"]:
        mpm_text = scrape_direct(mpm_url, timeout=10)
        if not (mpm_text.startswith("Direct fetch failed") or mpm_text.startswith("Direct fetch returned HTTP")):
            results.append(f"[MPM Official Portal]\n{mpm_text}")
            break
    else:
        results.append("[MPM Official Portal] MPM portal temporarily unavailable.")

    return "\n\n---\n\n".join(results) if results else "MUET data temporarily unavailable."


@tool
def get_website_news_and_events() -> str:
    """
    Scrapes the TAR UMT website for official news archives, newsletters, and formal announcements.
    For student activities, clubs, or social events, use get_recent_campus_events instead.
    """
    results = []
    # Note: campus-newsletters/subimage/ consistently times out — replaced with working URLs
    for label, url in [
        ("TAR UMT Latest News",      "https://www.tarc.edu.my/news_archive/highlights/news/"),
        ("TAR UMT Highlights",       "https://www.tarc.edu.my/news_archive/highlights/"),
    ]:
        text = scrape_via_scraperapi(url)
        if text.startswith("Error:") or text.startswith("ScraperAPI connection failed"):
            results.append(f"[{label}] {text}")
        else:
            results.append(f"[{label}]\n{text}")
    return "\n\n---\n\n".join(results) if results else "Campus event data temporarily unavailable."


@tool
def search_and_read_tarumt_website(query: str) -> str:
    """
    Searches the official TAR UMT website (tarc.edu.my) for the given query and
    scrapes the live content of the top matching pages. Use this to fetch ANY
    real-time information, announcements, or specific details not covered by the
    internal knowledge base.
    
    Args:
        query: What to search for on the TAR UMT website.
    """
    try:
        from ddgs import DDGS
        with DDGS() as ddgs:
            results = list(ddgs.text(f"site:tarc.edu.my {query}", max_results=3))

        if not results:
            return f"No pages found on tarc.edu.my for query: '{query}'."

        scraped_content = []
        for res in results:
            url   = res.get("href")
            title = res.get("title", "Unknown Page")
            if not url:
                continue

            text = scrape_via_scraperapi(url)
            if "Error:" in text or "failed" in text.lower():
                scraped_content.append(f"--- SOURCE: {title} ({url}) ---\n[Could not read: {text}]")
            else:
                scraped_content.append(f"--- SOURCE: {title} ({url}) ---\n{text}")

        if not scraped_content:
            return "Found search results but could not read any live pages."

        return "\n\n".join(scraped_content)

    except ImportError:
        return "Web scraping tools unavailable (install ddgs)."
    except Exception as e:
        return f"Live website search failed: {e}"


@tool
def fallback_web_search(query: str) -> str:
    """
    Performs a DuckDuckGo web search for information not covered by the internal
    knowledge base or other specialized tools. Use as a last resort.

    Args:
        query: The search query to execute.
    """
    try:
        from ddgs import DDGS
        with DDGS() as ddgs:
            results = list(ddgs.text(f"{query} TAR UMT", max_results=5))
        if not results:
            return "No web search results found."
        return "\n\n".join(
            f"• [{r.get('title','')}]\n  {r.get('body','')}\n  Source: {r.get('href','')}"
            for r in results
        )
    except ImportError:
        return "Web search unavailable (install ddgs)."
    except Exception as e:
        return f"Web search failed ({e})."


@tool
def scrape_tarumt_about_info_live(topic: str) -> str:
    """
    Real-time live scraper for specific TAR UMT 'About' pages. Use this to fetch the
    most up-to-date live information instead of relying on offline documents.
    
    Args:
        topic: The specific topic to scrape. Must be one of:
               'annual-report', 'roadmap', 'staff-directory', 'our-key-strengths', 
               'board-of-trustees', 'board-of-governors', 'alumni-council', 'philosophy-mission-vision'
    """
    urls = {
        'annual-report': 'https://www.tarc.edu.my/tarc-umt/annual-report/',
        'roadmap': 'https://portal.tarc.edu.my/portal/roadmap/index.jsp',
        'staff-directory': 'https://www.tarc.edu.my/staffDirectory.jsp?cat_id=FDAA0D41-8967-4EAD-BE89-9BE26F147C47&fmenuid=5B689C00-D205-4D5C-A521-A77CB5420C2A',
        'our-key-strengths': 'https://www.tarc.edu.my/tarc-umt/our-key-strengths/',
        'board-of-trustees': 'https://www.tarc.edu.my/tarc-umt/the-board-of-trustees/',
        'board-of-governors': 'https://www.tarc.edu.my/tarc-umt/the-board-of-governors/',
        'alumni-council': 'https://www.tarc.edu.my/tarc-umt/the-alumni-council/',
        'philosophy-mission-vision': 'https://www.tarc.edu.my/tarc-umt/philosophy-mission-vision/'
    }
    
    target_url = urls.get(topic.lower())
    if not target_url:
        return f"Invalid topic '{topic}'. Please choose from: {', '.join(urls.keys())}"
        
    text = scrape_via_scraperapi(target_url)
    if text.startswith("Error:") or text.startswith("ScraperAPI connection failed") or text.startswith("ScraperAPI returned status code"):
        return f"Failed to live-scrape {target_url}: {text}"
        
    return f"--- LIVE DATA FROM {target_url} ---\n\n{text}"
