"""
diag_fast.py  —  Fast connectivity diagnostic for TARUMT Bot live tools.
Run:  python diag_fast.py
"""
import os, sys, time, requests, urllib.parse
sys.stdout.reconfigure(encoding='utf-8')
from dotenv import load_dotenv
load_dotenv(override=True)

def ok(label, detail=""):
    print(f"  [PASS] {label}" + (f"  ->  {str(detail)[:120]}" if detail else ""))

def fail(label, detail=""):
    print(f"  [FAIL] {label}" + (f"  ->  {str(detail)[:200]}" if detail else ""))

def warn(label, detail=""):
    print(f"  [WARN] {label}" + (f"  ->  {str(detail)[:200]}" if detail else ""))

results = {}

def p(status, label, detail=""):
    results[label] = status
    {"PASS": ok, "FAIL": fail, "WARN": warn}[status](label, detail)

print("\n" + "="*60)
print("  TARUMT BOT - Live Tools Diagnostic")
print("="*60)

# ── 1. API Keys ───────────────────────────────────────────────
print("\n[1] API Key Presence")
key_map = {
    "OPENROUTER_API_KEY":     os.getenv("OPENROUTER_API_KEY",""),
    "GROQ_API_KEY":           os.getenv("GROQ_API_KEY",""),
    "SCRAPER_API_KEY":        os.getenv("SCRAPER_API_KEY",""),
    "OPENWEATHERMAP_API_KEY": os.getenv("OPENWEATHERMAP_API_KEY",""),
    "APIFY_API_TOKEN":        os.getenv("APIFY_API_TOKEN",""),
}
for k, v in key_map.items():
    p("PASS" if v else "FAIL", k, v[:8]+"..." if v else "MISSING")

# ── 2. OpenWeatherMap ─────────────────────────────────────────
print("\n[2] OpenWeatherMap (Campus Weather)")
OWM = os.getenv("OPENWEATHERMAP_API_KEY","").strip()
try:
    r = requests.get("https://api.openweathermap.org/data/2.5/weather",
                     params={"q":"Setapak,MY","appid":OWM,"units":"metric"}, timeout=10)
    if r.status_code == 200:
        d = r.json()
        p("PASS","OpenWeatherMap", f"{d['weather'][0]['description']}, {d['main']['temp']}C")
    else:
        p("FAIL","OpenWeatherMap", f"HTTP {r.status_code}: {r.text[:120]}")
except Exception as e:
    p("FAIL","OpenWeatherMap", str(e))

# ── 3. OpenRouter ─────────────────────────────────────────────
print("\n[3] OpenRouter (Primary LLM)")
OR = os.getenv("OPENROUTER_API_KEY","").strip()
try:
    r = requests.get("https://openrouter.ai/api/v1/models",
                     headers={"Authorization":f"Bearer {OR}"}, timeout=10)
    if r.status_code == 200:
        models = r.json().get("data",[])
        free = [m["id"] for m in models if "free" in m.get("id","")][:3]
        p("PASS","OpenRouter", f"{len(models)} models | free samples: {free}")
    else:
        p("FAIL","OpenRouter", f"HTTP {r.status_code}")
except Exception as e:
    p("FAIL","OpenRouter", str(e))

# ── 4. Groq ───────────────────────────────────────────────────
print("\n[4] Groq (Fallback LLM)")
GROQ = os.getenv("GROQ_API_KEY","").strip()
try:
    r = requests.get("https://api.groq.com/openai/v1/models",
                     headers={"Authorization":f"Bearer {GROQ}"}, timeout=10)
    if r.status_code == 200:
        models = r.json().get("data",[])
        p("PASS","Groq", f"{len(models)} models | {[m['id'] for m in models[:2]]}")
    else:
        p("FAIL","Groq", f"HTTP {r.status_code}: {r.text[:80]}")
except Exception as e:
    p("FAIL","Groq", str(e))

# ── 5. Apify ──────────────────────────────────────────────────
print("\n[5] Apify (Social Media Sync)")
APIFY = os.getenv("APIFY_API_TOKEN","").strip()
try:
    r = requests.get("https://api.apify.com/v2/users/me",
                     headers={"Authorization":f"Bearer {APIFY}"}, timeout=10)
    if r.status_code == 200:
        d = r.json().get("data",{})
        p("PASS","Apify", f"user={d.get('username','?')} plan={d.get('plan',{}).get('id','?')}")
    else:
        p("FAIL","Apify", f"HTTP {r.status_code}: {r.text[:80]}")
except Exception as e:
    p("FAIL","Apify", str(e))

# ── 6. DuckDuckGo ─────────────────────────────────────────────
print("\n[6] DuckDuckGo Search")
try:
    from duckduckgo_search import DDGS
    with DDGS() as ddgs:
        res = list(ddgs.text("TAR UMT courses", max_results=3))
    if res:
        p("PASS","DuckDuckGo", f"{len(res)} results | '{res[0].get('title','')[:60]}'")
    else:
        p("WARN","DuckDuckGo", "0 results (possibly rate-limited)")
except ImportError:
    p("FAIL","DuckDuckGo", "duckduckgo-search not installed -> pip install duckduckgo-search")
except Exception as e:
    p("FAIL","DuckDuckGo", str(e))

# ── 7. ScraperAPI ─────────────────────────────────────────────
print("\n[7] ScraperAPI Page Tests (no JS render - fast mode)")
SCRAPER = os.getenv("SCRAPER_API_KEY","").strip()
pages = [
    ("Alumni Council",          "https://www.tarc.edu.my/tarc-umt/the-alumni-council/"),
    ("Board of Trustees",       "https://www.tarc.edu.my/tarc-umt/the-board-of-trustees/"),
    ("Board of Governors",      "https://www.tarc.edu.my/tarc-umt/the-board-of-governors/"),
    ("Campus News & Events",    "https://www.tarc.edu.my/news_archive/highlights/campus-newsletters/subimage/"),
    ("MUET (tarc.edu.my)",      "https://www.tarc.edu.my/examinations/a/muet/"),
    ("MUET (mpm.edu.my)",       "https://www.mpm.edu.my/en/muet"),
    ("Library Events",          "https://library.tarc.edu.my/events-activities"),
    ("Key Strengths",           "https://www.tarc.edu.my/tarc-umt/our-key-strengths/"),
    ("Philosophy/Vision",       "https://www.tarc.edu.my/tarc-umt/philosophy-mission-vision/"),
    ("Annual Report",           "https://www.tarc.edu.my/tarc-umt/annual-report/"),
    ("Staff Directory",         "https://www.tarc.edu.my/staffDirectory.jsp?cat_id=FDAA0D41-8967-4EAD-BE89-9BE26F147C47"),
]
if not SCRAPER:
    p("FAIL","ScraperAPI", "SCRAPER_API_KEY missing - all scraping will fail")
else:
    for label, url in pages:
        enc = urllib.parse.quote(url, safe="")
        api_url = f"http://api.scraperapi.com?api_key={SCRAPER}&url={enc}"
        try:
            t0 = time.time()
            r = requests.get(api_url, timeout=25)
            elapsed = time.time() - t0
            if r.status_code == 200 and len(r.text) > 300:
                p("PASS", f"ScraperAPI -> {label}", f"HTTP 200 | {len(r.text):,} chars | {elapsed:.1f}s")
            elif r.status_code == 200:
                p("WARN", f"ScraperAPI -> {label}", f"HTTP 200 but sparse: {len(r.text)} chars | {elapsed:.1f}s")
            else:
                p("FAIL", f"ScraperAPI -> {label}", f"HTTP {r.status_code} | {r.text[:80]}")
        except requests.Timeout:
            p("FAIL", f"ScraperAPI -> {label}", "Timeout (>25s)")
        except Exception as e:
            p("FAIL", f"ScraperAPI -> {label}", str(e))

# ── Summary ───────────────────────────────────────────────────
print("\n" + "="*60)
passed = sum(1 for v in results.values() if v=="PASS")
warned = sum(1 for v in results.values() if v=="WARN")
failed = sum(1 for v in results.values() if v=="FAIL")
print(f"  SUMMARY: {passed} PASS  |  {warned} WARN  |  {failed} FAIL")
if failed:
    print("  FAILURES:")
    for k,v in results.items():
        if v == "FAIL":
            print(f"    ✗ {k}")
if warned:
    print("  WARNINGS:")
    for k,v in results.items():
        if v == "WARN":
            print(f"    ! {k}")
print("="*60 + "\n")
