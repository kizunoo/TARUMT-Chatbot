"""
sync_socials.py
---------------
Standalone background sync script for TAR UMT campus social media posts.

Architecture:
  - Intended to run on a cron schedule (e.g. every 6 hours) or manually.
  - Calls the Apify Instagram Scraper API for each account in TARGET_ACCOUNTS.
  - Parses returned JSON post objects and UPSERTs them into the `campus_events`
    table in tarumt_bot.db, keyed by post_url to avoid duplicates.
  - The AI agent (rag_engine.py) reads from this table at query-time via the
    `get_recent_campus_events` tool — no live Meta scraping at query time.

Usage:
  python sync_socials.py                   # sync all accounts
  python sync_socials.py --account tarumt.official   # sync one account

Schedule (Windows Task Scheduler / Linux cron):
  0 */6 * * * cd /path/to/tarumt_bot && python sync_socials.py >> logs/sync.log 2>&1
"""

import os
import sys
import json
import logging
import argparse
import requests
from datetime import datetime, timezone

from dotenv import load_dotenv
load_dotenv(override=True)

# ── Optional Gemini Vision for image OCR ─────────────────────────────────────
try:
    from google import genai as _genai
    _gemini_client = _genai.Client(api_key=os.getenv("GOOGLE_API_KEY", ""))
except Exception:
    _gemini_client = None

# ---------------------------------------------------------------------------
# Logging
# ---------------------------------------------------------------------------
sys.stdout.reconfigure(encoding='utf-8')
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    handlers=[logging.StreamHandler(sys.stdout)],
)
logger = logging.getLogger("sync_socials")

# ---------------------------------------------------------------------------
# Target accounts
# ---------------------------------------------------------------------------
# Each entry is a dict with:
#   handle   – Instagram/Facebook username
#   platform – 'instagram' | 'facebook'
#   label    – human-readable label stored in `source` column
# ---------------------------------------------------------------------------
TARGET_ACCOUNTS = [
    # Only the main official TAR UMT account
    {"handle": "tarumt.official", "platform": "instagram", "label": "TAR UMT Official"},
]

# ---------------------------------------------------------------------------
# Config
# ---------------------------------------------------------------------------
APIFY_API_TOKEN = os.getenv("APIFY_API_TOKEN", "")
# Apify actor for Instagram:  apify/instagram-scraper
# Apify actor for Facebook:   apify/facebook-posts-scraper
APIFY_ACTOR_MAP = {
    "instagram": "apify~instagram-scraper",
    "facebook":  "apify~facebook-posts-scraper",
}
POSTS_PER_ACCOUNT = int(os.getenv("SYNC_POSTS_LIMIT", "10"))  # how many recent posts to fetch


# ---------------------------------------------------------------------------
# Keyword extraction (lightweight — no NLP dependency required)
# ---------------------------------------------------------------------------
KEYWORD_HINTS = [
    "event", "workshop", "seminar", "talk", "career", "fair", "open day",
    "competition", "hackathon", "internship", "orientation", "registration",
    "deadline", "exam", "result", "scholarship", "club", "sports", "concert",
    "cultural", "bursary", "fee", "intake", "convocation", "graduation",
]

def extract_keywords(text: str) -> str:
    """Return a comma-separated list of matched keywords found in `text`."""
    if not text:
        return ""
    text_lower = text.lower()
    found = [kw for kw in KEYWORD_HINTS if kw in text_lower]
    return ", ".join(found)


# ---------------------------------------------------------------------------
# Apify API call
# ---------------------------------------------------------------------------
def fetch_posts_from_apify(handle: str, platform: str) -> list[dict]:
    """
    Calls the appropriate Apify actor for the given handle and platform.
    Returns a list of raw post dicts. Returns [] on any error.
    """
    if not APIFY_API_TOKEN:
        logger.error(
            "APIFY_API_TOKEN is not set in .env — cannot fetch posts. "
            "Add it to .env and re-run."
        )
        return []

    actor_id = APIFY_ACTOR_MAP.get(platform)
    if not actor_id:
        logger.warning("Unknown platform '%s' for handle '%s'. Skipping.", platform, handle)
        return []

    # ── Build actor input payload ─────────────────────────────────────────
    if platform == "instagram":
        actor_input = {
            "directUrls": [f"https://www.instagram.com/{handle}/"],
            "resultsType": "posts",
            "resultsLimit": POSTS_PER_ACCOUNT,
            "addParentData": False,
        }
    else:  # facebook
        actor_input = {
            "startUrls": [{"url": f"https://www.facebook.com/{handle}/"}],
            "maxPosts": POSTS_PER_ACCOUNT,
        }

    run_url = f"https://api.apify.com/v2/acts/{actor_id}/run-sync-get-dataset-items"
    headers = {"Authorization": f"Bearer {APIFY_API_TOKEN}"}

    try:
        logger.info("  → Calling Apify actor '%s' for @%s ...", actor_id, handle)
        resp = requests.post(
            run_url,
            json=actor_input,
            headers=headers,
            timeout=120,  # Apify runs can take up to 60 s
        )
        resp.raise_for_status()
        items = resp.json()
        logger.info("  ✓ Received %d items for @%s", len(items), handle)
        return items if isinstance(items, list) else []
    except requests.HTTPError as e:
        logger.error("  ✗ Apify HTTP error for @%s: %s", handle, e)
    except Exception as e:
        logger.error("  ✗ Unexpected error for @%s: %s", handle, e)
    return []


# ---------------------------------------------------------------------------
# Parse Apify post → CampusEvent fields
# ---------------------------------------------------------------------------
def parse_post(item: dict, platform: str, source_label: str, handle: str) -> dict | None:
    """
    Normalises an Apify post dict into a flat dict ready for DB insertion.
    Returns None if the post has no usable text.
    """
    # ── Extract text ──────────────────────────────────────────────────────
    # ── Detect Apify error items ────────────────────────────────────────────
    # When Instagram blocks scraping, Apify returns {url, username, error, errorDescription}
    if item.get("error") or item.get("errorDescription"):
        logger.warning(
            "    Apify error for @%s: %s",
            handle,
            item.get("errorDescription") or item.get("error", "unknown error"),
        )
        return None

    text = (
        item.get("caption")          # Instagram
        or item.get("text")          # Facebook
        or item.get("body")
        or item.get("description")
        or ""
    ).strip()

    # Don't discard image-only posts — Vision OCR will enrich them later
    # Only skip if there's genuinely no text AND no images
    has_images = bool(
        item.get("displayUrl")
        or item.get("images")
        or item.get("sidecars")
        or item.get("childPosts")
    )
    if not text and not has_images:
        return None

    # ── Extract timestamp ─────────────────────────────────────────────────
    raw_ts = (
        item.get("timestamp")
        or item.get("time")
        or item.get("date")
        or item.get("created_time")
    )
    date_posted: datetime | None = None
    if isinstance(raw_ts, (int, float)):
        date_posted = datetime.fromtimestamp(raw_ts, tz=timezone.utc).replace(tzinfo=None)
    elif isinstance(raw_ts, str):
        for fmt in ("%Y-%m-%dT%H:%M:%S.%f+%f", "%Y-%m-%dT%H:%M:%SZ", "%Y-%m-%dT%H:%M:%S"):
            try:
                date_posted = datetime.strptime(raw_ts[:19], fmt[:len(raw_ts[:19])])
                break
            except ValueError:
                continue

    # ── Extract URL ───────────────────────────────────────────────────────
    post_url = (
        item.get("url")
        or item.get("postUrl")
        or item.get("shortCode") and f"https://www.instagram.com/p/{item['shortCode']}/"
        or None
    )

    # ── Extract image URLs ────────────────────────────────────────────────
    image_urls: list[str] = []
    if item.get("displayUrl"):
        image_urls.append(item["displayUrl"])
    for img in item.get("images", []):
        url = img if isinstance(img, str) else img.get("url") or img.get("src", "")
        if url and url not in image_urls:
            image_urls.append(url)
    # Sidecar / carousel children
    for child in item.get("sidecars", []) or item.get("childPosts", []):
        child_url = child.get("displayUrl") or child.get("url", "")
        if child_url and child_url not in image_urls:
            image_urls.append(child_url)
    # Cap at 5 images to avoid huge payloads
    image_urls = image_urls[:5]

    return {
        "source":             f"{platform}_{handle}",
        "post_text":          text[:4000],   # cap to avoid huge blobs
        "date_posted":        date_posted,
        "extracted_keywords": extract_keywords(text),
        "post_url":           post_url,
        "raw_json":           json.dumps(item, ensure_ascii=False)[:8000],
        "synced_at":          datetime.utcnow(),
        # image_urls is a transient field used for OCR enrichment — not stored
        "_image_urls":        image_urls,
    }


# ---------------------------------------------------------------------------
# Image OCR via Gemini Vision
# ---------------------------------------------------------------------------
def describe_post_images(post: dict) -> str:
    """
    If the post has images and little/no caption text, call Gemini Vision
    to extract readable text (e.g. event flyer details) from the images.
    Returns any additional text extracted, or empty string.
    """
    import time
    if not _gemini_client:
        return ""
    image_urls = post.get("_image_urls", [])
    if not image_urls:
        return ""
    # Only enrich if text is short — posts with very long captions are already informative
    # Image-only posts (len 0) always pass through
    existing_text = post.get("post_text", "")
    if len(existing_text) > 600:
        return ""
    try:
        from google.genai import types as _gtypes
        parts = [_gtypes.Part.from_text(
            text=(
                "This is an Instagram post from TAR UMT (Tunku Abdul Rahman University of Management and Technology). "
                "Carefully read all visible text in the image(s) including event flyers, posters, banners, and overlays. "
                "Extract and return: event name, date, time, venue, and any other relevant details. "
                "If no event details are visible, describe the image briefly. "
                "Be concise and factual."
            )
        )]
        for url in image_urls:
            try:
                img_resp = requests.get(url, timeout=10)
                img_resp.raise_for_status()
                content_type = img_resp.headers.get("Content-Type", "image/jpeg")
                parts.append(_gtypes.Part.from_bytes(
                    data=img_resp.content,
                    mime_type=content_type.split(";")[0].strip(),
                ))
            except Exception as img_err:
                logger.warning("    Could not fetch image %s: %s", url, img_err)
        if len(parts) == 1:
            # No images fetched successfully
            return ""
        # Retry once on rate-limit (RESOURCE_EXHAUSTED)
        for attempt in range(2):
            try:
                response = _gemini_client.models.generate_content(
                    model="gemini-2.5-flash",
                    contents=parts,
                )
                extracted = response.text.strip()
                logger.info("    [Vision OCR] Extracted %d chars from %d image(s)", len(extracted), len(parts) - 1)
                return extracted
            except Exception as api_err:
                err_str = str(api_err)
                if "RESOURCE_EXHAUSTED" in err_str and attempt == 0:
                    # Parse retry delay from error message
                    import re
                    delay_match = re.search(r"retry in (\d+\.?\d*)s", err_str)
                    wait = float(delay_match.group(1)) if delay_match else 15.0
                    logger.warning("    [Vision OCR] Rate limited — waiting %.0fs before retry...", wait)
                    time.sleep(wait + 1)
                else:
                    logger.warning("    Gemini Vision OCR failed: %s", api_err)
                    return ""
        return ""
    except Exception as e:
        logger.warning("    Gemini Vision OCR failed: %s", e)
        return ""


# ---------------------------------------------------------------------------
# Database upsert
# ---------------------------------------------------------------------------
def upsert_posts(parsed_posts: list[dict]) -> tuple[int, int]:
    """
    INSERTs new posts and skips duplicates (keyed by post_url).
    Returns (inserted_count, skipped_count).
    """
    # Import here so the script can be run standalone without the full app loaded
    import sys, pathlib
    sys.path.insert(0, str(pathlib.Path(__file__).parent))

    from database import SessionLocal, create_tables
    from models import CampusEvent

    create_tables()
    db = SessionLocal()
    inserted = skipped = 0

    try:
        for p in parsed_posts:
            # Dedup by post_url if available; otherwise always insert
            if p.get("post_url"):
                exists = (
                    db.query(CampusEvent)
                    .filter(CampusEvent.post_url == p["post_url"])
                    .first()
                )
                if exists:
                    # Update synced_at and raw_json but keep the record
                    exists.synced_at          = p["synced_at"]
                    exists.extracted_keywords = p["extracted_keywords"]
                    skipped += 1
                    continue

            event = CampusEvent(**p)
            db.add(event)
            inserted += 1

        db.commit()
    except Exception as e:
        db.rollback()
        logger.error("DB upsert failed: %s", e)
        raise
    finally:
        db.close()

    return inserted, skipped


# ---------------------------------------------------------------------------
# Main sync loop
# ---------------------------------------------------------------------------
def sync_account(account: dict) -> None:
    handle   = account["handle"]
    platform = account["platform"]
    label    = account["label"]
    source   = f"{platform}_{handle}"

    logger.info("Syncing [%s] @%s (%s)...", platform.upper(), handle, label)

    raw_posts = fetch_posts_from_apify(handle, platform)
    if not raw_posts:
        logger.info("  No posts returned for @%s — skipping DB step.", handle)
        return

    parsed = []
    for item in raw_posts:
        post = parse_post(item, platform, label, handle)
        if post:
            # Enrich with image OCR if caption is short
            extra_text = describe_post_images(post)
            if extra_text:
                separator = "\n\n[Image content]: " if post["post_text"] else "[Image content]: "
                post["post_text"] = (post["post_text"] + separator + extra_text)[:4000]
                post["extracted_keywords"] = extract_keywords(post["post_text"])
            # Remove transient image_urls field before DB insert
            post.pop("_image_urls", None)
            parsed.append(post)

    if not parsed:
        logger.info("  All posts had empty text for @%s — nothing to insert.", handle)
        return

    inserted, skipped = upsert_posts(parsed)
    logger.info(
        "  ✓ @%s → %d inserted, %d already up-to-date.",
        handle, inserted, skipped
    )


def main() -> None:
    parser = argparse.ArgumentParser(description="Sync TAR UMT social media to campus_events table.")
    parser.add_argument(
        "--account", "-a",
        default=None,
        help="Sync only this handle (e.g. tarumt.official). Omit to sync all.",
    )
    args = parser.parse_args()

    accounts = TARGET_ACCOUNTS
    if args.account:
        accounts = [a for a in TARGET_ACCOUNTS if a["handle"] == args.account]
        if not accounts:
            logger.error("No account with handle '%s' found in TARGET_ACCOUNTS.", args.account)
            sys.exit(1)

    logger.info("=== TAR UMT Social Media Sync ===")
    logger.info("Accounts to sync: %d", len(accounts))

    for account in accounts:
        try:
            sync_account(account)
        except Exception as e:
            logger.error("Failed to sync @%s: %s", account["handle"], e)

    logger.info("=== Sync complete ===")


if __name__ == "__main__":
    main()
