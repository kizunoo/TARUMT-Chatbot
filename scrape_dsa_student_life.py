"""
scrape_dsa_student_life.py
--------------------------
Scrapes the TAR UMT Department of Student Affairs (DSA) website for
student life PDFs and saves them into the /knowledge_base folder.

Categories targeted:
  - Bus / Transportation schedules
  - Student Handbook
  - Soft Skills / Graduate Attributes
  - Financial Aid / Freshmen Guide / PTPTN
  - Code of Conduct / Dress Code
  - Other useful DSA documents (orientation, insurance, etc.)
"""

import os
import re
import time
import urllib.parse
import requests
from bs4 import BeautifulSoup

# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------

SAVE_DIR = os.path.abspath("knowledge_base")
os.makedirs(SAVE_DIR, exist_ok=True)

BASE_URL = "https://www.tarc.edu.my"

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/120.0.0.0 Safari/537.36"
    )
}

# Delay between requests to be polite (seconds)
REQUEST_DELAY = 1.0

# ---------------------------------------------------------------------------
# Target pages to crawl for PDF links
# ---------------------------------------------------------------------------

# Tier-0: Direct PDF URLs with known filenames (guaranteed downloads regardless of keyword match)
# Add any PDF URLs here that are hard to discover via crawling.
KNOWN_DIRECT_PDFS = {
    # Bus schedule — direct link found manually (not linked from any crawled sub-page)
    "https://www.tarc.edu.my/files/dsa/7280A641-84F2-44C7-ADAD-540EB77D5197.pdf": "Bus_Schedule.pdf",
}

# Tier-1: Pages known to contain or link directly to DSA PDFs
TARGET_PAGES = [
    # DSA main landing page (contains direct nav PDF links)
    "https://www.tarc.edu.my/dsa/",
    "https://www.tarc.edu.my/dsa/index.jsp",

    # Transportation / Bus schedules
    "https://www.tarc.edu.my/dsa/a/transportation/university-college-bus-service/",
    "https://www.tarc.edu.my/dsa/contentsub.jsp?cat_id=4AC01156-AAFE-4009-AF1C-9C3ED4C67A17&fmenuid=A1033CEF-C7F4-46CD-BBEA-CE61FCE149C2",

    # Financial Aid
    "https://www.tarc.edu.my/dsa/financial-aid/financial-aid/",
    "https://www.tarc.edu.my/dsa/financial-aid/scholarships-grants/",
    "https://www.tarc.edu.my/dsa/financial-aid/study-loans/",
    "https://www.tarc.edu.my/dsa/financial-aid/ptptn/",
    "https://www.tarc.edu.my/dsa/financial-aid/faq/",

    # Soft Skills
    "https://www.tarc.edu.my/dsa/a/soft-skills/soft-skills/",

    # Student Handbook / Co-curricular / Dress code
    "https://www.tarc.edu.my/dsa/a/co-curricular-course/co-curricular-courses/",
    "https://www.tarc.edu.my/dsa/a/student-dress-code/",

    # Personal safety / First aid
    "https://www.tarc.edu.my/dsa/personal-safety/personal-safety/",
    "https://www.tarc.edu.my/dsa/first-aid-unit/",

    # Accommodation
    "https://www.tarc.edu.my/dsa/a/accommodation/accommodation-kl-main-campus/",

    # Vehicle entry / Insurance / Locker
    "https://www.tarc.edu.my/dsa/a/vehicle-entry-pass/application-for-vehicle-entry-pass-car-and-motorcycle/",
    "https://www.tarc.edu.my/dsa/a/students-insurance-scheme/",
    "https://www.tarc.edu.my/dsa/a/locker-services/",

    # SRC
    "https://www.tarc.edu.my/dsa/src/",

    # DSA contact (sometimes has forms as PDFs)
    "https://www.tarc.edu.my/dsa/content.jsp?cat_id=22031B62-1D61-4EE8-A4B2-7CF320129907&fmenuid=",
]

# ---------------------------------------------------------------------------
# Keyword filter — a PDF must match at least one of these groups to be saved.
# Each group is a tuple of keywords: ALL must appear in the combined
# (link text + URL) string for the group to match.
# Groups are OR-ed together (any group matching => download).
# ---------------------------------------------------------------------------

KEYWORD_GROUPS = [
    # Bus / transportation schedules
    ("bus",),
    ("schedule",),
    ("transport",),
    ("route",),

    # Student Handbook
    ("student", "handbook"),
    ("handbook",),

    # Soft Skills / Graduate Attributes
    ("soft", "skill"),
    ("graduate", "attribute"),
    ("soft skills",),

    # Financial Aid / scholarships / loans
    ("financial", "aid"),
    ("scholarship",),
    ("ptptn",),
    ("study", "loan"),
    ("bursary",),
    ("freshmen", "guide"),
    ("freshmen",),
    ("financial",),

    # Code of conduct / rules
    ("code", "conduct"),
    ("dress", "code"),
    ("regulation",),

    # Other useful DSA docs
    ("orientation",),
    ("insurance",),
    ("co-curricular",),
    ("cocurricular",),
    ("counselling",),
    ("career",),
    ("application", "form"),
    ("flow", "diagram"),
    ("booklet",),
    ("certificate",),
]

# Explicitly blocked keywords — skip if any appear in the URL (avoids
# downloading completely unrelated university-wide PDFs)
BLOCKED_URL_KEYWORDS = [
    "admission",
    "academic-calendar",
    "bursary/content",
    "brochure",
    "prospectus",
    "syllabi",
    "result",
]


def matches_any_keyword_group(link_text: str, url: str) -> tuple[bool, str]:
    """
    Returns (True, matched_group_description) if the link text + URL together
    contain keywords from at least one KEYWORD_GROUPS entry.
    """
    combined = (link_text + " " + url).lower()
    for group in KEYWORD_GROUPS:
        if all(kw in combined for kw in group):
            return True, " + ".join(group)
    return False, ""


def is_blocked(url: str) -> bool:
    """Returns True if the URL contains any blocked keyword."""
    url_lower = url.lower()
    return any(bk in url_lower for bk in BLOCKED_URL_KEYWORDS)


def clean_filename(name: str) -> str:
    """
    Converts a link text string into a safe, readable filename.
    Removes special characters, collapses whitespace/dashes to underscores.
    """
    cleaned = re.sub(r"[^\w\s\-]", "", name)
    cleaned = re.sub(r"[\s\-]+", "_", cleaned)
    cleaned = cleaned.strip("_")
    return cleaned if cleaned else "dsa_document"


def derive_filename(link_text: str, abs_url: str, section_label: str) -> str:
    """
    Determines the best human-readable filename for a PDF.
    Priority:
      1. Link text (if descriptive, >6 chars, not a UUID)
      2. URL filename (if not a UUID and descriptive)
      3. Section label + URL basename
    """
    url_basename = urllib.parse.unquote(os.path.basename(abs_url.split("?")[0]))
    url_stem = os.path.splitext(url_basename)[0]

    is_uuid = bool(
        re.match(
            r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$",
            url_stem.lower(),
        )
    )

    text_clean = link_text.strip()
    is_text_descriptive = len(text_clean) > 6 and not re.match(r"^[0-9a-f\-]{36}$", text_clean.lower())

    if is_text_descriptive:
        return clean_filename(text_clean)
    elif not is_uuid and len(url_stem) > 4:
        return clean_filename(url_stem)
    elif section_label:
        return clean_filename(section_label)
    else:
        return "dsa_document"


def download_file(url: str, filepath: str) -> bool:
    """Downloads a file and writes it to disk. Returns True on success."""
    try:
        response = requests.get(url, headers=HEADERS, stream=True, timeout=30)
        response.raise_for_status()

        # Verify it is actually a PDF by checking content-type
        content_type = response.headers.get("Content-Type", "").lower()
        if "pdf" not in content_type and "octet-stream" not in content_type:
            print(f"    [SKIP] Not a PDF content-type: {content_type}")
            return False

        with open(filepath, "wb") as f:
            for chunk in response.iter_content(chunk_size=8192):
                if chunk:
                    f.write(chunk)
        return True
    except Exception as e:
        print(f"    [ERROR] Download failed: {e}")
        return False


def fetch_page(url: str) -> BeautifulSoup | None:
    """Fetches a page and returns its BeautifulSoup, or None on failure."""
    try:
        res = requests.get(url, headers=HEADERS, timeout=15)
        res.raise_for_status()
        return BeautifulSoup(res.text, "html.parser")
    except Exception as e:
        print(f"  [ERROR] Could not fetch {url}: {e}")
        return None


def collect_pdf_links_from_soup(soup: BeautifulSoup, page_url: str) -> list[tuple[str, str]]:
    """
    Extracts all (absolute_url, link_text) pairs for PDF links on the page.
    Includes href links AND src attributes that point to PDFs (rare but present).
    """
    pairs = []
    seen = set()

    for tag in soup.find_all("a", href=True):
        href = tag["href"].strip()
        if ".pdf" not in href.lower():
            continue
        abs_url = urllib.parse.urljoin(page_url, href)
        text = " ".join(tag.get_text(separator=" ").split())
        if abs_url not in seen:
            seen.add(abs_url)
            pairs.append((abs_url, text))

    return pairs


def scrape():
    print("=" * 65)
    print("  TARUMT DSA STUDENT LIFE PDF SCRAPER")
    print("=" * 65)
    print(f"  Output directory : {SAVE_DIR}")
    print(f"  Target pages     : {len(TARGET_PAGES)}")
    print("=" * 65 + "\n")

    visited_pages: set[str] = set()
    downloaded_urls: set[str] = set()
    downloaded_filenames: set[str] = set()  # lowercase for case-insensitive dedup
    total_downloaded = 0
    total_skipped = 0

    # --- Tier-0: Download known direct PDFs first ---
    print("--- Downloading known direct PDFs ---")
    for pdf_url, pdf_filename in KNOWN_DIRECT_PDFS.items():
        filepath = os.path.join(SAVE_DIR, pdf_filename)
        if os.path.exists(filepath):
            print(f"  [EXISTS] {pdf_filename} — skipping.")
            downloaded_urls.add(pdf_url)
            downloaded_filenames.add(pdf_filename.lower())
            continue
        print(f"  [DIRECT] Downloading '{pdf_filename}'")
        print(f"           URL: {pdf_url}")
        success = download_file(pdf_url, filepath)
        if success:
            size_kb = os.path.getsize(filepath) / 1024
            print(f"           -> SAVED ({size_kb:.1f} KB)")
            total_downloaded += 1
            downloaded_urls.add(pdf_url)
            downloaded_filenames.add(pdf_filename.lower())
        else:
            if os.path.exists(filepath) and os.path.getsize(filepath) == 0:
                os.remove(filepath)
        time.sleep(REQUEST_DELAY)
    print()

    for page_url in TARGET_PAGES:
        if page_url in visited_pages:
            continue
        visited_pages.add(page_url)

        print(f"Scanning: {page_url}")
        soup = fetch_page(page_url)
        if not soup:
            print()
            continue

        # Detect section heading for context
        heading_el = soup.find(["h1", "h2", "h3", "h4"])
        section_label = heading_el.get_text(strip=True) if heading_el else "DSA"

        pdf_links = collect_pdf_links_from_soup(soup, page_url)
        print(f"  Found {len(pdf_links)} PDF link(s) on page.")

        for abs_url, link_text in pdf_links:
            # Skip if already processed
            if abs_url in downloaded_urls:
                continue

            # Skip if the URL is in the blocked list
            if is_blocked(abs_url):
                print(f"  [SKIP-BLOCKED] {abs_url}")
                total_skipped += 1
                continue

            # Apply keyword filter
            matched, reason = matches_any_keyword_group(link_text, abs_url)
            if not matched:
                print(f"  [SKIP-KEYWORD] '{link_text[:60]}' | {os.path.basename(abs_url)}")
                total_skipped += 1
                continue

            downloaded_urls.add(abs_url)

            # Build filename
            base_name = derive_filename(link_text, abs_url, section_label)
            filename = f"{base_name}.pdf"

            # Deduplicate filename
            counter = 1
            unique_filename = filename
            while (
                unique_filename.lower() in downloaded_filenames
                or os.path.exists(os.path.join(SAVE_DIR, unique_filename))
            ):
                unique_filename = f"{base_name}_{counter}.pdf"
                counter += 1
            filename = unique_filename
            downloaded_filenames.add(filename.lower())

            filepath = os.path.join(SAVE_DIR, filename)

            print(f"  [MATCH] '{link_text[:55]}' => '{filename}'")
            print(f"          Keyword: [{reason}] | URL: {abs_url}")

            success = download_file(abs_url, filepath)
            if success:
                size_kb = os.path.getsize(filepath) / 1024
                print(f"          -> SAVED ({size_kb:.1f} KB)")
                total_downloaded += 1
            else:
                # Remove empty/bad file if created
                if os.path.exists(filepath) and os.path.getsize(filepath) == 0:
                    os.remove(filepath)

            time.sleep(REQUEST_DELAY)

        print()

    print("=" * 65)
    print(f"  Scraping complete!")
    print(f"  PDFs downloaded : {total_downloaded}")
    print(f"  Links skipped   : {total_skipped}")
    print(f"  Saved to        : {SAVE_DIR}")
    print("=" * 65)


if __name__ == "__main__":
    scrape()
