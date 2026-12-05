"""final_verify.py — quick check after fixes"""
import sys, os, warnings, requests
sys.stdout.reconfigure(encoding='utf-8')
warnings.filterwarnings('ignore')
from dotenv import load_dotenv
load_dotenv(override=True)
from bs4 import BeautifulSoup
import re

print('=== Final Verification ===')

# 1. DuckDuckGo
print('\n[1] DuckDuckGo Search')
try:
    from duckduckgo_search import DDGS
    with DDGS() as ddgs:
        res = list(ddgs.text('TAR UMT MUET examination', max_results=3))
    print(f'  [PASS] {len(res)} results')
    if res:
        print(f'         First: {res[0]["title"][:70]}')
except Exception as e:
    print(f'  [FAIL] {e}')

# 2. MPM direct fetch
print('\n[2] MPM MUET Direct Fetch')
headers = {'User-Agent': 'Mozilla/5.0 Chrome/124.0'}
for url in ['https://muet.mpm.edu.my', 'https://www.mpm.edu.my']:
    try:
        r = requests.get(url, headers=headers, timeout=12, verify=False)
        soup = BeautifulSoup(r.text, 'html.parser')
        for tag in soup(['script', 'style', 'nav']):
            tag.decompose()
        text = soup.get_text(separator=' ', strip=True)
        print(f'  [PASS] {url} -> HTTP {r.status_code} | {len(text)} chars | {text[:80]}')
        break
    except Exception as e:
        print(f'  [WARN] {url} -> {e}')

# 3. DuckDuckGo site:tarc.edu.my
print('\n[3] DuckDuckGo site:tarc.edu.my search')
try:
    from duckduckgo_search import DDGS
    with DDGS() as ddgs:
        res = list(ddgs.text('site:tarc.edu.my alumni council', max_results=3))
    print(f'  [PASS] {len(res)} results')
    for r in res:
        print(f'         - {r["title"][:70]}')
except Exception as e:
    print(f'  [FAIL] {e}')

print('\n=== Done ===')
