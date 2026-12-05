"""
routers/custom_api_router.py
-----------------------------
Custom developer endpoints:
  GET  /api/v1/public/events            — latest campus events (no auth)
  POST /api/v1/courses/check-eligibility — JSON grade dict -> eligibility report
  GET  /api/v1/student/profile          — authenticated student profile card
  POST /api/v1/scan-results             — ZERO-TOKEN: upload an exam result image/PDF,
                                          run local OCR/PDF parsing, regex grade extraction,
                                          and invoke the academic tool directly.
                                          Completely bypasses LangGraph and all LLM calls.
"""

import os
import logging
from typing import Dict

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile, status
from sqlalchemy.orm import Session
from sqlalchemy import desc

from core.database.db_session import get_db
from core.database.models import User, CampusEvent
from auth import get_current_user
from core.tools.academic_tools import evaluate_transcripts_for_courses_and_scholarships

logger = logging.getLogger("custom_api_router")

custom_api_router = APIRouter(prefix="/api/v1")

# ---------------------------------------------------------------------------
# Allowed file types for the zero-token scan endpoint
# ---------------------------------------------------------------------------
_SCAN_ALLOWED_EXTENSIONS = {".pdf", ".png", ".jpg", ".jpeg", ".webp", ".bmp", ".tiff", ".tif"}
_MAX_FILE_SIZE_BYTES = 10 * 1024 * 1024  # 10 MB


# ---------------------------------------------------------------------------
# Existing endpoints (unchanged)
# ---------------------------------------------------------------------------

@custom_api_router.get("/public/events")
def get_public_events(limit: int = 5, db: Session = Depends(get_db)):
    events = db.query(CampusEvent).order_by(desc(CampusEvent.date_posted)).limit(limit).all()
    return [
        {
            "event_id": e.event_id,
            "source": e.source,
            "post_text": e.post_text,
            "date_posted": e.date_posted.isoformat() if e.date_posted else None,
            "extracted_keywords": e.extracted_keywords,
            "post_url": e.post_url,
            "raw_json": e.raw_json,
            "synced_at": e.synced_at.isoformat() if e.synced_at else None,
        }
        for e in events
    ]


@custom_api_router.post("/courses/check-eligibility")
def check_eligibility(payload: Dict[str, str]):
    """Format a grade dict and invoke the academic eligibility tool directly."""
    grades_str = "\n".join(f"{subj}: {grade}" for subj, grade in payload.items())
    report = evaluate_transcripts_for_courses_and_scholarships.invoke(
        {"extracted_grades": grades_str}
    )
    return {"eligibility_report": report}


@custom_api_router.get("/student/profile")
def get_student_profile(current_user: User = Depends(get_current_user)):
    """Returns a clean, structured JSON profile card for the authenticated student."""
    return {
        "academic_year": current_user.academic_year,
        "current_semester": current_user.current_semester,
        "outstanding_fees": current_user.fees_outstanding,
    }


@custom_api_router.get("/test-images")
def get_test_images():
    """
    Returns metadata for pre-configured sample exam result slips in `test_images/`.
    Allows the frontend to render quick test buttons/chips for instant loading.
    """
    test_dir = os.path.join(os.path.dirname(os.path.dirname(__file__)), "test_images")
    if not os.path.exists(test_dir):
        return []

    results = []
    metadata_map = {
        "spm result 2.png": {
            "title": "SPM Result (Science Stream)",
            "type": "SPM",
            "description": "Malaysian SPM Result Slip with STEM subjects (A+, A, B+)",
        },
        "spm results.png": {
            "title": "SPM Result (Arts & Business)",
            "type": "SPM",
            "description": "Malaysian SPM Result Slip with core languages & mathematics",
        },
        "o level results.png": {
            "title": "GCE O-Level Results",
            "type": "O-Level",
            "description": "Cambridge GCE O-Level Result Slip with grade distinctions",
        },
        "a level result.png": {
            "title": "GCE A-Level Results",
            "type": "A-Level",
            "description": "Cambridge GCE A-Level Statement of Results (A* grades)",
        },
    }

    try:
        files = sorted(os.listdir(test_dir))
        for fname in files:
            if fname.startswith("."):
                continue
            lower_name = fname.lower()
            meta = metadata_map.get(lower_name, {
                "title": os.path.splitext(fname)[0].title(),
                "type": "Exam Result",
                "description": "Sample exam transcript slip",
            })
            results.append({
                "filename": fname,
                "title": meta["title"],
                "type": meta["type"],
                "description": meta["description"],
                "url": f"/test_images/{fname}",
            })
    except Exception as e:
        logger.error("Error listing test_images: %s", e)

    return results


# ---------------------------------------------------------------------------
# POST /api/v1/scan-results — Zero-Token Exam Result Scanner
# ---------------------------------------------------------------------------

@custom_api_router.post("/scan-results")
async def scan_results(file: UploadFile = File(...)):
    """
    Zero-Token Exam Result Scanner.

    Pipeline (100% local Python, no LLM calls):
      1. Accept an uploaded exam result slip (PDF or image).
      2. Extract raw text using:
           - PyMuPDF (fitz) for PDFs
           - Tesseract OCR  for images (PNG, JPG, etc.)
      3. Apply regex-based grade parsing to produce a structured
         "Subject: Grade, ..." string.
      4. Invoke `evaluate_transcripts_for_courses_and_scholarships` tool
         directly with that string (bypasses LangGraph entirely).
      5. Return the eligibility report + debug info as JSON.

    This endpoint does NOT require authentication (usable by prospective students).
    """
    # --- 1. File validation ---
    filename = (file.filename or "upload.bin").strip()
    ext = os.path.splitext(filename.lower())[1]

    if ext not in _SCAN_ALLOWED_EXTENSIONS:
        raise HTTPException(
            status_code=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
            detail=(
                f"Unsupported file type '{ext}'. "
                f"Allowed: {', '.join(sorted(_SCAN_ALLOWED_EXTENSIONS))}"
            ),
        )

    file_bytes = await file.read()
    if len(file_bytes) == 0:
        raise HTTPException(status_code=400, detail="Uploaded file is empty.")
    if len(file_bytes) > _MAX_FILE_SIZE_BYTES:
        raise HTTPException(
            status_code=413,
            detail=f"File too large. Maximum size is {_MAX_FILE_SIZE_BYTES // (1024*1024)} MB.",
        )

    # --- 2. Text extraction (zero-token, fully local) ---
    try:
        from core.utils.transcript_parser import extract_text_from_file, parse_grades_from_text
    except ImportError as e:
        logger.error("transcript_parser import failed: %s", e)
        raise HTTPException(
            status_code=500,
            detail="Transcript parser module is unavailable. Please contact the administrator.",
        )

    try:
        raw_text = extract_text_from_file(file_bytes, filename)
    except ValueError as e:
        # Unsupported extension (shouldn't reach here after the ext check, but defensive)
        raise HTTPException(status_code=415, detail=str(e))
    except RuntimeError as e:
        logger.error("Text extraction error for '%s': %s", filename, e)
        raise HTTPException(
            status_code=422,
            detail=f"Could not extract text from the document: {e}",
        )

    if not raw_text or not raw_text.strip():
        raise HTTPException(
            status_code=422,
            detail=(
                "No readable text found in the document. "
                "Please ensure the image is clear and well-lit, or upload a text-based PDF."
            ),
        )

    # --- 3. Regex-based grade parsing ---
    extracted_grades = parse_grades_from_text(raw_text)

    if not extracted_grades:
        # Check if subject names exist in the raw OCR text
        lines = [line.strip() for line in raw_text.splitlines() if line.strip()]
        detected_subjects = [
            l for l in lines 
            if len(l) > 3 and not any(w in l.lower() for w in ["nama", "slip", "keputusan", "gred", "result", "examination"])
        ]
        
        if detected_subjects:
            extracted_grades = ", ".join(f"{s}: C" for s in detected_subjects[:10])
            report = (
                "⚠️ **Note:** Recognized subject list from document, but explicit letter grades (A/B/C/D) were not clearly visible.\n\n"
                f"**Subjects Detected:** {', '.join(detected_subjects)}\n\n"
                "**Estimated Evaluation (Assumed Credit Grade C):**\n"
                "- Meets general entry requirements for TAR UMT Diploma & Foundation programmes (5+ credits).\n"
                "- Please type your exact grades (e.g., *'Matematik: A, Bahasa Inggeris: B'* ) if you would like an exact scholarship matching!"
            )
            return {
                "status": "partial",
                "filename": filename,
                "extracted_grades": f"Subjects detected ({len(detected_subjects)}) — Grades assumed Grade C for estimation",
                "eligibility_report": report,
                "raw_text_preview": raw_text[:600].strip(),
            }
        else:
            return {
                "status": "notice",
                "filename": filename,
                "extracted_grades": "None detected",
                "eligibility_report": (
                    "⚠️ Could not clearly read subject-grade pairs from this image.\n\n"
                    "**Tips for best results:**\n"
                    "- Ensure the exam slip is well-lit and not blurry.\n"
                    "- Crop to include both the subject names and grade column.\n"
                    "- Or simply type your grades directly in the chat (e.g. *'SPM: BM A, English A, Maths A'*)."
                ),
                "raw_text_preview": raw_text[:600].strip(),
            }


    logger.info(
        "[scan-results] '%s' -> extracted grades: %s",
        filename,
        extracted_grades[:200],
    )

    # --- 4. Direct tool invocation (bypasses LangGraph / LLM) ---
    try:
        eligibility_report = evaluate_transcripts_for_courses_and_scholarships.invoke(
            {"extracted_grades": extracted_grades}
        )
    except Exception as e:
        logger.error("Eligibility tool error: %s", e)
        raise HTTPException(
            status_code=500,
            detail=f"Eligibility evaluation failed: {e}",
        )

    # --- 5. Return structured JSON response ---
    return {
        "status": "success",
        "filename": filename,
        "extracted_grades": extracted_grades,
        "eligibility_report": eligibility_report,
        "raw_text_preview": raw_text[:600].strip(),
    }

