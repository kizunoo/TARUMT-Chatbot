"""
test_scan_pipeline.py
----------------------
Local integration test for the zero-token OCR + grade parsing pipeline.
Tests both the parser utility directly AND the HTTP endpoint.

Usage:
    python test_scan_pipeline.py
"""

import os
import sys
import json
import requests

TEST_IMAGES_DIR = os.path.join(os.path.dirname(__file__), "test_images")
SERVER_URL = "http://localhost:8000"

# --------------------------------------------------------------------------
# 1. Unit-test the parser directly (no server needed)
# --------------------------------------------------------------------------
def test_parser_direct():
    print("\n" + "="*60)
    print("TEST 1: Direct parser unit test (no server)")
    print("="*60)

    sys.path.insert(0, os.path.dirname(__file__))
    from core.utils.transcript_parser import extract_text_from_file, parse_grades_from_text

    test_files = [f for f in os.listdir(TEST_IMAGES_DIR) if not f.startswith(".")]
    print(f"Found {len(test_files)} test files in {TEST_IMAGES_DIR}:\n")

    for fname in sorted(test_files):
        fpath = os.path.join(TEST_IMAGES_DIR, fname)
        with open(fpath, "rb") as f:
            file_bytes = f.read()

        print(f"  File: {fname}")
        print(f"  Size: {len(file_bytes):,} bytes")

        try:
            raw_text = extract_text_from_file(file_bytes, fname)
            print(f"  OCR chars extracted: {len(raw_text)}")
            if raw_text.strip():
                preview = raw_text.strip()[:300].replace("\n", " | ")
                print(f"  OCR preview: {preview!r}")

            grades = parse_grades_from_text(raw_text)
            if grades:
                print(f"  ✅ Parsed grades: {grades}")
            else:
                print(f"  ⚠️  No grades parsed (OCR text may need preprocessing)")
        except RuntimeError as e:
            print(f"  ❌ Extraction error: {e}")
        except Exception as e:
            print(f"  ❌ Unexpected error: {e}")
        print()


# --------------------------------------------------------------------------
# 2. HTTP endpoint test (server must be running)
# --------------------------------------------------------------------------
def test_endpoint():
    print("\n" + "="*60)
    print("TEST 2: HTTP endpoint POST /api/v1/scan-results")
    print("="*60)

    # Health check first
    try:
        health = requests.get(f"{SERVER_URL}/health", timeout=5)
        if not health.ok:
            print(f"  ⚠️  Server health check failed (HTTP {health.status_code})")
            print("  Make sure the server is running: uvicorn main:app --reload")
            return
        print(f"  ✅ Server is up: {health.json()}")
    except requests.ConnectionError:
        print(f"  ❌ Cannot connect to server at {SERVER_URL}")
        print("  Start it with: uvicorn main:app --reload --port 8000")
        return

    test_files = [f for f in os.listdir(TEST_IMAGES_DIR) if not f.startswith(".")]
    print()

    for fname in sorted(test_files):
        fpath = os.path.join(TEST_IMAGES_DIR, fname)
        print(f"  Uploading: {fname}")

        with open(fpath, "rb") as f:
            files = {"file": (fname, f, "image/png")}
            try:
                res = requests.post(
                    f"{SERVER_URL}/api/v1/scan-results",
                    files=files,
                    timeout=30,
                )
            except requests.RequestException as e:
                print(f"    ❌ Request failed: {e}\n")
                continue

        print(f"  HTTP Status: {res.status_code}")
        try:
            data = res.json()
        except Exception:
            print(f"  ❌ Non-JSON response: {res.text[:200]}\n")
            continue

        if res.ok:
            print(f"  ✅ Status: {data.get('status')}")
            print(f"  Extracted grades: {data.get('extracted_grades', 'N/A')}")
            report = data.get("eligibility_report", "")
            # Just print the first 3 lines of the report
            report_lines = [l for l in report.split("\n") if l.strip()][:4]
            print(f"  Report preview:")
            for line in report_lines:
                print(f"    {line}")
        else:
            err = data.get("detail", data)
            print(f"  ⚠️  Error: {err}")
        print()


# --------------------------------------------------------------------------
# Run both tests
# --------------------------------------------------------------------------
if __name__ == "__main__":
    test_parser_direct()
    test_endpoint()
    print("Done.")
