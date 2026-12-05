import os
import re
import urllib.parse
import requests
from bs4 import BeautifulSoup

# Directory to save PDFs
SAVE_DIR = os.path.abspath("knowledge_base")
os.makedirs(SAVE_DIR, exist_ok=True)

# List of target URLs to scan
TARGET_URLS = [
    "https://www.tarc.edu.my/admissions/academic-calendar/",
    "https://www.tarc.edu.my/admissions/new-student/academic-calendar/",
    "https://www.tarc.edu.my/bursary/content.jsp?cat_id=5AA0377F-4E7F-494A-8EB4-CEF5CE4DD7AE",
    "https://www.tarc.edu.my/bursary/malaysian-student-fees-guide/",
    "https://www.tarc.edu.my/bursary/additional-fees-for-bachelor-degrees-with-dual-award/",
    "https://www.tarc.edu.my/bursary/additional-fees-for-bachelor-degrees-with-professional-qualification/",
    "https://www.tarc.edu.my/bursary/guidelines-on-payment-of-fees/",
    "https://www.tarc.edu.my/bursary/refund-of-fees-for-newly-registered-student/",
    "https://www.tarc.edu.my/bursary/application-for-refund-of-caution-money/",
    "https://www.tarc.edu.my/admissions/e-brochure/"
]

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
}

def extract_years(text):
    """Finds all 4-digit numbers in the text."""
    return [int(y) for y in re.findall(r'\b\d{4}\b', text)]

def evaluate_pdf(url, link_text, page_title, page_url):
    """
    Evaluates if a PDF should be downloaded based on strict filtering:
    - Contains '2026' or '2027' in link text or URL.
    - Ignore if link text or URL references '2025' or earlier.
    - Fallback to page context (title, URL) if the link itself is generic.
    """
    text_lower = link_text.lower()
    url_lower = url.lower()
    page_title_lower = page_title.lower()
    page_url_lower = page_url.lower()
    
    link_combined = f"{text_lower} {url_lower}"
    context_combined = f"{page_title_lower} {page_url_lower}"
    
    link_years = extract_years(link_combined)
    context_years = extract_years(context_combined)
    
    has_26_27_in_link = any(y in link_years for y in [2026, 2027])
    has_26_27_in_context = any(y in context_years for y in [2026, 2027])
    
    has_earlier_in_link = any(y <= 2025 for y in link_years)
    has_earlier_in_context = any(y <= 2025 for y in context_years)
    
    is_generic = (
        len(link_text.strip()) <= 12 or 
        any(g in text_lower for g in ["download", "pdf", "click", "here", "view", "link"])
    )
    
    if has_26_27_in_link:
        if not has_earlier_in_link:
            return True, "link_match"
        else:
            return False, f"ignored_link_contains_earlier_year_{link_years}"
            
    if is_generic and has_26_27_in_context:
        if not has_earlier_in_context:
            return True, "context_match"
        else:
            return False, f"ignored_context_contains_earlier_year_{context_years}"
            
    # If no year is found, check if either the context or link references 2025 or earlier
    if has_earlier_in_link or (is_generic and has_earlier_in_context):
        return False, "ignored_earlier_year_referenced"
        
    return False, "no_target_year_match"

def clean_filename(name):
    """Cleans a string to make it a safe, readable filename."""
    # Replace non-word characters with underscore
    cleaned = re.sub(r'[^\w\s-]', '', name)
    cleaned = re.sub(r'[\s-]+', '_', cleaned)
    cleaned = cleaned.strip('_')
    # Prevent empty filenames
    if not cleaned:
        cleaned = "downloaded_file"
    return cleaned

def download_file(url, filepath):
    """Downloads a file stream and writes it to disk."""
    try:
        response = requests.get(url, headers=HEADERS, stream=True, timeout=20)
        response.raise_for_status()
        with open(filepath, 'wb') as f:
            for chunk in response.iter_content(chunk_size=8192):
                if chunk:
                    f.write(chunk)
        return True
    except Exception as e:
        print(f"Error downloading {url}: {e}")
        return False

def scrape():
    print("=" * 60)
    print("STARTING TARUMT CALENDARS AND FEES SCRAPER")
    print("=" * 60)
    print(f"Targeting {len(TARGET_URLS)} starting page(s)...")
    print(f"Saving downloaded PDFs to: {SAVE_DIR}\n")
    
    processed_urls = set()
    downloaded_filenames = set()
    total_downloaded = 0
    
    for page_url in TARGET_URLS:
        print(f"Scanning page: {page_url}")
        try:
            res = requests.get(page_url, headers=HEADERS, timeout=15)
            res.raise_for_status()
        except Exception as e:
            print(f"  [ERROR] Failed to fetch page {page_url}: {e}\n")
            continue
            
        soup = BeautifulSoup(res.text, 'html.parser')
        
        # Get page title
        page_title = soup.title.string if soup.title else ""
        page_title = page_title.strip() if page_title else "TARUMT Bursary"
        
        # Try to find page heading (H4 or H1 etc.) as extra context
        heading_el = soup.find(['h1', 'h2', 'h3', 'h4'])
        heading = heading_el.text.strip() if heading_el else page_title
        
        # Find all pdf links
        links = soup.find_all('a', href=True)
        pdf_links = []
        for a in links:
            href = a['href'].strip()
            # Check if href points to a PDF
            if '.pdf' in href.lower():
                pdf_links.append((href, a.text.strip()))
                
        print(f"  Found {len(pdf_links)} total PDF link(s). Evaluating...")
        
        for href, text in pdf_links:
            # Resolve absolute URL
            abs_url = urllib.parse.urljoin(page_url, href)
            if abs_url in processed_urls:
                continue
            processed_urls.add(abs_url)
            
            # Clean link text
            cleaned_text = " ".join(text.split())
            
            # Evaluate PDF
            should_dl, reason = evaluate_pdf(abs_url, cleaned_text, heading, page_url)
            
            if should_dl:
                is_context_match = (reason == "context_match")
                
                # Determine readable filename
                base_name = cleaned_text
                url_filename = urllib.parse.unquote(os.path.basename(abs_url))
                url_filename_base = os.path.splitext(url_filename)[0]
                
                # Check if URL filename is more descriptive than link text (and not a UUID)
                is_uuid = bool(re.match(r'^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$', url_filename_base.lower()))
                is_url_filename_descriptive = (
                    not is_uuid and (
                        "202" in url_filename_base or 
                        len(url_filename_base) > len(base_name)
                    )
                )
                
                if (is_context_match or not base_name or len(base_name) <= 12) and is_url_filename_descriptive:
                    base_name = url_filename_base
                elif is_context_match or not base_name or len(base_name) <= 12:
                    base_name = heading
                    
                filename_base = clean_filename(base_name)
                filename = f"{filename_base}.pdf"
                
                # Deduplicate filename if needed
                counter = 1
                unique_filename = filename
                while unique_filename.lower() in downloaded_filenames or os.path.exists(os.path.join(SAVE_DIR, unique_filename)):
                    unique_filename = f"{filename_base}_{counter}.pdf"
                    counter += 1
                filename = unique_filename
                
                downloaded_filenames.add(filename.lower())
                filepath = os.path.join(SAVE_DIR, filename)
                
                print(f"  [MATCH] Downloading: '{cleaned_text}' -> '{filename}' (Reason: {reason})")
                print(f"    URL: {abs_url}")
                success = download_file(abs_url, filepath)
                if success:
                    print("    -> SUCCESS")
                    total_downloaded += 1
                else:
                    print("    -> FAILED")
            else:
                # Log why it was skipped for debugging
                if "ignored" in reason or reason == "no_target_year_match":
                    pass # We can keep logs concise
                else:
                    print(f"  [SKIP] '{cleaned_text}' (Reason: {reason})")
                    
        print("-" * 60)
        
    print(f"\nScraping finished. Total new files downloaded: {total_downloaded}")
    print("=" * 60)

if __name__ == "__main__":
    scrape()
