"""
run_ocr_test.py  — quick local test of all test_images
"""
import sys, os
sys.path.insert(0, os.path.dirname(__file__))

from core.utils.transcript_parser import extract_text_from_file, parse_grades_from_text
from core.tools.academic_tools import evaluate_transcripts_for_courses_and_scholarships

TEST_DIR = os.path.join(os.path.dirname(__file__), "test_images")

files = sorted([f for f in os.listdir(TEST_DIR) if not f.startswith(".")])
print(f"Testing {len(files)} images in {TEST_DIR}\n")

all_ok = True

for fname in files:
    path = os.path.join(TEST_DIR, fname)
    with open(path, "rb") as f:
        data = f.read()

    print(f"{'='*60}")
    print(f"FILE : {fname}  ({len(data):,} bytes)")
    print(f"{'='*60}")

    # Step 1 — OCR
    try:
        raw = extract_text_from_file(data, fname)
        print(f"OCR  : {len(raw)} chars extracted")
        preview = raw.strip()[:250].replace("\n", " | ")
        print(f"TEXT : {repr(preview)}")
    except Exception as e:
        print(f"OCR  : FAILED — {e}")
        all_ok = False
        print()
        continue

    # Step 2 — Parse grades
    grades = parse_grades_from_text(raw)
    if grades:
        print(f"GRADES: {grades}")
    else:
        print("GRADES: !! NO GRADES DETECTED !!")
        all_ok = False
        print()
        continue

    # Step 3 — Eligibility tool (zero-token)
    try:
        report = evaluate_transcripts_for_courses_and_scholarships.invoke(
            {"extracted_grades": grades}
        )
        lines = [l for l in report.strip().split("\n") if l.strip()]
        print(f"REPORT (first 5 lines):")
        for line in lines[:5]:
            print(f"  {line}")
    except Exception as e:
        print(f"TOOL : FAILED — {e}")
        all_ok = False

    print()

print("=" * 60)
print("RESULT:", "ALL PASS [OK]" if all_ok else "SOME TESTS FAILED [FAIL]")
print("=" * 60)
