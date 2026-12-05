"""
diag_live_tools.py
------------------
Diagnostic script to verify all live website tracking tools work correctly.
Run with: python diag_live_tools.py
"""

import os, sys, time, textwrap, requests, urllib.parse
from dotenv import load_dotenv

load_dotenv(override=True)

PASS  = "\033[92m[PASS]\033[0m"
FAIL  = "\033[91m[FAIL]\033[0m"
WARN  = "\033[93m[WARN]\033[0m"
INFO  = "\033[94m[INFO]\033[0m"

results = {}

def section(title):
    print(f"\n{'='*60}")
    print(f"  {title}")
    print('='*60)

def ok(label, detail=""):
    results[label] = "PASS"
    print(f"  {PASS} {label}" + (f"\n         {detail[:120]}" if detail else ""))

def fail(label, detail=""):
    results[label] = "FAIL"
    print(f"  {FAIL} {label}" + (f"\n         {detail[:200]}" if detail else ""))

def warn(label, detail=""):
    results[label] = "WARN"
    print(f"  {WARN} {label}" + (f"\n         {detail[:200]}" if detail else ""))

# ─────────────────────────────────────────────────────────────────────────────
# 1. API Keys present?
# ─────────────────────────────────────────────────────────────────────────────
section("1. API Key Presence Check")

keys = {
    "OPENROUTER_API_KEY": os.getenv("OPENROUTER_API_KEY", ""),
    "GROQ_API_KEY":       os.getenv("GROQ_API_KEY", ""),
    "SCRAPER_API_KEY":    os.getenv("SCRAPER_API_KEY", ""),
    "OPENWEATHERMAP_API_KEY": os.getenv("OPENWEATHERMAP_API_KEY", ""),
    "APIFY_API_TOKEN":    os.getenv("APIFY_API_TOKEN", ""),
    "SERPAPI_API_KEY":    os.getenv("SERPAPI_API_KEY", ""),
}
for k, v in keys.items():
    if v and v not in ("your_openweathermap_key_here", ""):
        ok(k, f"Set ({v[:8]}...)")
    else:
        fail(k, "MISSING or placeholder value")

# ─────────────────────────────────────────────────────────────────────────────
# 2. ScraperAPI connectivity + TAR UMT pages
# ─────────────────────────────────────────────────────────────────────────────
section("2. ScraperAPI — TAR UMT Page Scraping")

SCRAPER_KEY = os.getenv("SCRAPER_API_KEY", "").strip()

def scrape(url, label, timeout=40):
    if not SCRAPER_KEY:
        fail(label, "SCRAPER_API_KEY missing")
        return None
    encoded = urllib.parse.quote(url, safe="")
    api_url = f"http://api.scraperapi.com?api_key={SCRAPER_KEY}&url={encoded}&render=true"
    try:
        t0 = time.time()
        r = requests.get(api_url, timeout=timeout)
        elapsed = time.time() - t0
        if r.status_code == 200 and len(r.text) > 200:
            ok(label, f"HTTP 200 | {len(r.text):,} chars | {elapsed:.1f}s")
            return r.text
        else:
            fail(label, f"HTTP {r.status_code} | {len(r.text)} chars | {elapsed:.1f}s")
            return None
    except Exception as e:
        fail(label, str(e))
        return None

# All pages the bot may scrape
scrape_targets = [
    ("https://www.tarc.edu.my/examinations/a/muet/",                          "MUET page (tarc.edu.my)"),
    ("https://www.mpm.edu.my/en/muet",                                        "MUET page (mpm.edu.my)"),
    ("https://www.tarc.edu.my/news_archive/highlights/campus-newsletters/subimage/", "Campus News & Events"),
    ("https://library.tarc.edu.my/events-activities",                         "Library Events"),
    ("https://www.tarc.edu.my/tarc-umt/the-alumni-council/",                  "About: Alumni Council"),
    ("https://www.tarc.edu.my/tarc-umt/the-board-of-trustees/",              "About: Board of Trustees"),
    ("https://www.tarc.edu.my/tarc-umt/the-board-of-governors/",             "About: Board of Governors"),
    ("https://www.tarc.edu.my/tarc-umt/annual-report/",                      "About: Annual Report"),
    ("https://www.tarc.edu.my/tarc-umt/our-key-strengths/",                  "About: Our Key Strengths"),
    ("https://www.tarc.edu.my/tarc-umt/philosophy-mission-vision/",          "About: Philosophy/Mission/Vision"),
    ("https://www.tarc.edu.my/staffDirectory.jsp?cat_id=FDAA0D41-8967-4EAD-BE89-9BE26F147C47&fmenuid=5B689C00-D205-4D5C-A521-A77CB5420C2A",
                                                                               "Staff Directory"),
]
for url, label in scrape_targets:
    scrape(url, label)

# ─────────────────────────────────────────────────────────────────────────────
# 3. OpenWeatherMap
# ─────────────────────────────────────────────────────────────────────────────
section("3. OpenWeatherMap — Campus Weather")

OWM_KEY = os.getenv("OPENWEATHERMAP_API_KEY", "").strip()
if not OWM_KEY or OWM_KEY == "your_openweathermap_key_here":
    fail("OpenWeatherMap API", "Key missing or placeholder")
else:
    try:
        r = requests.get(
            "https://api.openweathermap.org/data/2.5/weather",
            params={"q": "Setapak,MY", "appid": OWM_KEY, "units": "metric"},
            timeout=10,
        )
        if r.status_code == 200:
            d = r.json()
            desc = d["weather"][0]["description"]
            temp = d["main"]["temp"]
            ok("OpenWeatherMap API", f"{desc}, {temp}°C in Setapak, KL")
        elif r.status_code == 401:
            fail("OpenWeatherMap API", "401 Unauthorized — invalid API key")
        elif r.status_code == 404:
            fail("OpenWeatherMap API", "404 — city 'Setapak,MY' not found")
        else:
            fail("OpenWeatherMap API", f"HTTP {r.status_code}: {r.text[:100]}")
    except Exception as e:
        fail("OpenWeatherMap API", str(e))

# ─────────────────────────────────────────────────────────────────────────────
# 4. DuckDuckGo Search
# ─────────────────────────────────────────────────────────────────────────────
section("4. DuckDuckGo Search (duckduckgo-search)")
try:
    from duckduckgo_search import DDGS
    with DDGS() as ddgs:
        res = list(ddgs.text("TAR UMT campus events site:tarc.edu.my", max_results=3))
    if res:
        ok("DuckDuckGo search", f"{len(res)} results — first: {res[0].get('title','')[:80]}")
    else:
        warn("DuckDuckGo search", "0 results returned (may be rate-limited)")
except ImportError:
    fail("DuckDuckGo search", "duckduckgo-search not installed  →  pip install duckduckgo-search")
except Exception as e:
    fail("DuckDuckGo search", str(e))

# ─────────────────────────────────────────────────────────────────────────────
# 5. OpenRouter / LLaMA reachability
# ─────────────────────────────────────────────────────────────────────────────
section("5. OpenRouter API (Primary LLM)")
OR_KEY = os.getenv("OPENROUTER_API_KEY", "").strip()
if not OR_KEY:
    fail("OpenRouter API", "Key missing")
else:
    try:
        r = requests.get(
            "https://openrouter.ai/api/v1/models",
            headers={"Authorization": f"Bearer {OR_KEY}"},
            timeout=10,
        )
        if r.status_code == 200:
            models = r.json().get("data", [])
            free_models = [m["id"] for m in models if "free" in m["id"]][:3]
            ok("OpenRouter API", f"{len(models)} models accessible. Free examples: {free_models}")
        elif r.status_code == 401:
            fail("OpenRouter API", "401 Unauthorized — invalid key")
        else:
            fail("OpenRouter API", f"HTTP {r.status_code}: {r.text[:100]}")
    except Exception as e:
        fail("OpenRouter API", str(e))

# ─────────────────────────────────────────────────────────────────────────────
# 6. Groq API (Fallback LLM)
# ─────────────────────────────────────────────────────────────────────────────
section("6. Groq API (Fallback LLM)")
GROQ_KEY = os.getenv("GROQ_API_KEY", "").strip()
if not GROQ_KEY:
    fail("Groq API", "Key missing")
else:
    try:
        r = requests.get(
            "https://api.groq.com/openai/v1/models",
            headers={"Authorization": f"Bearer {GROQ_KEY}"},
            timeout=10,
        )
        if r.status_code == 200:
            models = r.json().get("data", [])
            ok("Groq API", f"{len(models)} models available. e.g. {[m['id'] for m in models[:2]]}")
        elif r.status_code == 401:
            fail("Groq API", "401 Unauthorized — invalid key")
        else:
            fail("Groq API", f"HTTP {r.status_code}: {r.text[:100]}")
    except Exception as e:
        fail("Groq API", str(e))

# ─────────────────────────────────────────────────────────────────────────────
# 7. Apify (Social Media Sync)
# ─────────────────────────────────────────────────────────────────────────────
section("7. Apify API (Social Media Sync)")
APIFY_KEY = os.getenv("APIFY_API_TOKEN", "").strip()
if not APIFY_KEY:
    fail("Apify API", "Key missing")
else:
    try:
        r = requests.get(
            "https://api.apify.com/v2/users/me",
            headers={"Authorization": f"Bearer {APIFY_KEY}"},
            timeout=10,
        )
        if r.status_code == 200:
            d = r.json().get("data", {})
            username = d.get("username", "unknown")
            plan = d.get("plan", {}).get("id", "unknown")
            ok("Apify API", f"Authenticated as '{username}' | Plan: {plan}")
        elif r.status_code == 401:
            fail("Apify API", "401 Unauthorized — invalid token")
        else:
            fail("Apify API", f"HTTP {r.status_code}: {r.text[:100]}")
    except Exception as e:
        fail("Apify API", str(e))

# ─────────────────────────────────────────────────────────────────────────────
# Summary
# ─────────────────────────────────────────────────────────────────────────────
section("SUMMARY")
passed = sum(1 for v in results.values() if v == "PASS")
warned = sum(1 for v in results.values() if v == "WARN")
failed = sum(1 for v in results.values() if v == "FAIL")
print(f"  Total checks : {len(results)}")
print(f"  {PASS} Passed : {passed}")
print(f"  {WARN} Warned : {warned}")
print(f"  {FAIL} Failed : {failed}")

if failed:
    print("\n  Failed checks:")
    for k, v in results.items():
        if v == "FAIL":
            print(f"    ✗ {k}")
print()
