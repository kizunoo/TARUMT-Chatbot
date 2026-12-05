"""
core/utils/transcript_parser.py
--------------------------------
Zero-token document parsing pipeline for student exam result slips.

This module performs ALL extraction purely in Python:
  - PDF  -> PyMuPDF (fitz)  extracts embedded text layer
  - Image -> PaddleOCR      performs local deep learning OCR (no LLM calls)

Then `parse_grades_from_text` uses regex to identify subjects and grades
and formats them into the structured string expected by the academic tools.

NO LangGraph nodes, NO LLM API calls, ZERO token usage.
"""

import re
import io
import os
import logging
from typing import Optional

logger = logging.getLogger("transcript_parser")

try:
    from paddleocr import PaddleOCR
    # Initialize PaddleOCR globally to prevent loading models repeatedly.
    # enable_mkldnn=False avoids the pir::DoubleAttribute crash on Windows
    ocr_engine = PaddleOCR(lang='en', enable_mkldnn=False)
except ImportError:
    logger.warning("[transcript_parser] PaddleOCR not installed. Image extraction will fail.")
    ocr_engine = None


# ---------------------------------------------------------------------------
# Regex patterns
# ---------------------------------------------------------------------------

# Tabular: "SUBJECT NAME    GRADE" at end of line (2+ spaces between)
_ROW_PATTERN = re.compile(
    r"^(?P<subject>[A-Za-z][A-Za-z0-9 ,\'()/&:\-\.]+?)\s{2,}"
    r"(?P<grade>A\+|A-|A|B\+|B-|B|C\+|C-|C|D\+|D|E|F|G)\s*$",
    re.MULTILINE | re.IGNORECASE,
)

# SPM Inline: "SUBJECT  GRADE  DESCRIPTION" — grade followed by Malay description word(s)
# Handles: "MATEMATIK  A+  CEMERLANG TERTINGGI"  or  "BAHASA MELAYU  B  KEPUJIAN TINGGI"
_SPM_INLINE_PATTERN = re.compile(
    r"^(?P<subject>[A-Za-z][A-Za-z0-9 ,\'()/&:\-\.]+?)\s{2,}"
    r"(?P<grade>A\+|A-|A|B\+|B-|B|C\+|C-|C|D\+|D|E|F|G)\s{2,}"
    r"(?:CEMERLANG|KEPUJIAN|LULUS|GAGAL|GRED|DISTINCTION|MERIT|PASS|CREDIT|FAIL)\b",
    re.MULTILINE | re.IGNORECASE,
)

# Colon-delimited: "Subject: Grade"
_COLON_PATTERN = re.compile(
    r"^(?P<subject>[A-Za-z][A-Za-z0-9 ,\'()/&:\-\.]+?)\s*:\s*"
    r"(?P<grade>A\+|A-|A|B\+|B-|B|C\+|C-|C|D\+|D|E|F|G)(?=\s|$)",
    re.MULTILINE | re.IGNORECASE,
)

# SPM code-prefixed: "1449 MATEMATIK A+"  (comma allowed in subject name)
# Modified to \d{1,5} because PaddleOCR sometimes truncates leading digits of the code
_CODE_ROW_PATTERN = re.compile(
    r"^\d{1,5}\s+(?P<subject>[A-Za-z][A-Za-z0-9 ,\'()/&:\-\.]+?),?\s+"
    r"(?P<grade>A\+|A-|A|B\+|B-|B|C\+|C-|C|D\+|D|E|F|G)(?=\s|$)",
    re.MULTILINE | re.IGNORECASE,
)

# O-Level: "Subject (CODE) GCE OLevel GRADE"  or "GCE O Level GRADE"
_OLEVEL_SEGMENT = re.compile(
    r"(?P<subject>[A-Za-z][A-Za-z0-9 ()]+?)\s*\(\d{4}\)"
    r"[^|\n]*?GCE[\s\-]*O[\s\-]*Level"
    r"[^|\n]*?(?P<grade>A\+|A-|A|B\+|B-|B|C\+|C-|C|D\+|D|E|F|G)"
    r"(?=\s|$|\|)",
    re.IGNORECASE,
)

# A-Level: "Chemistry (9701) ... A* (AL) (97)"
_ALEVEL_SEGMENT = re.compile(
    r"(?P<subject>[A-Za-z][A-Za-z0-9 ]+?)\s*\(\d{4}\)"
    r".*?"
    r"(?P<grade>A\*\*?|A\+|A-|A|B\+|B-|B|C\+|C-|C|D|E|F|G)"
    r"\s*\(AL\)",
    re.IGNORECASE | re.DOTALL,
)

# Header/footer words that should never be treated as subject names
_BLACKLIST = {
    "nama", "name", "subject", "mata pelajaran", "grade", "gred", "no",
    "number", "tahun", "year", "slip", "result", "keputusan", "calon",
    "candidate", "kod", "code", "angka giliran", "ic", "ic number",
    "lulus", "gagal", "total", "jumlah", "tarikh", "date", "tanda tangan",
    "signature", "note", "nota", "markah", "marks", "peperiksaan",
    "examination", "pelajaran", "class", "kelas", "bahagian", "section",
    "a level", "o level", "spm", "stpm", "gcse", "qualification",
    "grade awarded", "your results",
    # Malay table headers that OCR picks up
    "nama mata pelajaran", "gred", "kepujian", "cemerlang",
    "malaysia", "no matrik", "angka giliran", "jabatan peperiksaan",
}



# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

def extract_text_from_file(file_bytes: bytes, filename: str) -> str:
    """
    Extract raw text from an uploaded file without any LLM calls.

    - PDF  : PyMuPDF (fitz) extracts embedded text layer.
    - Image: PaddleOCR performs deep learning-based OCR and spatial reconstruction.
    """
    ext = os.path.splitext(filename.lower())[1]

    if ext == ".pdf":
        return _extract_from_pdf(file_bytes)
    elif ext in {".png", ".jpg", ".jpeg", ".webp", ".bmp", ".tiff", ".tif"}:
        return _extract_from_image(file_bytes)
    else:
        raise ValueError(
            f"Unsupported file type '{ext}'. "
            "Supported: .pdf, .png, .jpg, .jpeg, .webp, .bmp, .tiff"
        )


def parse_grades_from_text(raw_text: str) -> str:
    """

    Strategy (in order):
      1a. O-Level pipe-segment pattern  (subject code + GCE O Level grade)
      1b. A-Level pipe-segment pattern  (subject code + star grade + (AL))
      2.  SPM inline description rows   (SUBJECT  GRADE  CEMERLANG/KEPUJIAN/...)
      3.  SPM code-prefixed rows        (KOD NAMA MATA PELAJARAN GRED)
      4.  Tabular rows                  (2+ spaces between subject and grade at EOL)
      5.  Colon-delimited               (Subject: Grade)

    Returns "Subject: Grade, ..." or empty string if nothing found.
    """
    if not raw_text or not raw_text.strip():
        return ""

    # Expand pipe separators to newlines so all patterns work uniformly
    pipe_text = raw_text.replace(" | ", "\n").replace("|", "\n")

    found: dict = {}

    # 1a. O-Level: "Subject (CODE) GCE OLevel GRADE"
    for m in _OLEVEL_SEGMENT.finditer(raw_text):
        subject = _clean_subject(m.group("subject"))
        grade   = m.group("grade").strip().upper()
        if subject and subject.lower() not in _BLACKLIST and grade:
            found[subject] = grade

    # 1b. A-Level primary — grade letter FOLLOWED BY (AL)
    if not found:
        for m in _ALEVEL_SEGMENT.finditer(pipe_text):
            subject = _clean_subject(m.group("subject"))
            grade   = _normalise_grade_token(m.group("grade").strip().upper())
            if subject and subject.lower() not in _BLACKLIST and grade:
                found[subject] = grade

    # 2. SPM inline description: "BAHASA MELAYU  B  KEPUJIAN TINGGI"
    if not found:
        for m in _SPM_INLINE_PATTERN.finditer(pipe_text):
            subject = _clean_subject(m.group("subject"))
            grade   = m.group("grade").strip().upper()
            if subject and subject.lower() not in _BLACKLIST:
                found[subject] = grade

    # 3. SPM code-prefixed
    if not found:
        for m in _CODE_ROW_PATTERN.finditer(pipe_text):
            subject = _clean_subject(m.group("subject"))
            grade   = m.group("grade").strip().upper()
            if subject and subject.lower() not in _BLACKLIST:
                found[subject] = grade

    # 4. Tabular
    if not found:
        for m in _ROW_PATTERN.finditer(pipe_text):
            subject = _clean_subject(m.group("subject"))
            grade   = m.group("grade").strip().upper()
            if subject and subject.lower() not in _BLACKLIST:
                found[subject] = grade

    # 5. Colon-delimited
    if not found:
        for m in _COLON_PATTERN.finditer(pipe_text):
            subject = _clean_subject(m.group("subject"))
            grade   = m.group("grade").strip().upper()
            if subject and subject.lower() not in _BLACKLIST:
                found[subject] = grade

    if not found:
        logger.warning("[transcript_parser] No grade pairs extracted from text.")
        return ""

    # Preserve qualification level metadata tag if present in raw OCR text
    raw_lower = raw_text.lower()
    if any(k in raw_lower for k in ["a level", "a-level", "gce as & a", "gce a level", "(al)"]):
        found["Qualification"] = "GCE A-Level"
    elif any(k in raw_lower for k in ["o level", "o-level", "gce o level"]):
        found["Qualification"] = "GCE O-Level"
    elif any(k in raw_lower for k in ["spm", "sijil pelajaran malaysia"]):
        found["Qualification"] = "SPM"

    return ", ".join(f"{subj}: {grade}" for subj, grade in found.items())



# ---------------------------------------------------------------------------
# OCR normalisation
# ---------------------------------------------------------------------------

def _normalise_grade_token(raw: str) -> str:
    """Map A-Level grade strings (A*, A**, etc.) to standard tokens."""
    mapping = {
        "A**": "A+", "A*": "A+", "A+": "A+",
        "A-": "A-",  "A": "A",
        "B+": "B+",  "B-": "B-", "B": "B",
        "C+": "C+",  "C-": "C-", "C": "C",
        "D+": "D+",  "D": "D",
        "E": "E",    "F": "F",   "G": "G",
    }
    return mapping.get(raw.upper(), raw.upper())


# ---------------------------------------------------------------------------
# Extraction engines
# ---------------------------------------------------------------------------

def _extract_from_pdf(file_bytes: bytes) -> str:
    """Extract text from PDF bytes using PyMuPDF (fitz)."""
    try:
        import fitz
    except ImportError:
        raise RuntimeError("PyMuPDF (fitz) is not installed. Run: pip install pymupdf")

    try:
        doc   = fitz.open(stream=io.BytesIO(file_bytes), filetype="pdf")
        pages = [page.get_text("text") for page in doc]
        doc.close()
        extracted = "\n".join(pages)
        logger.info("[transcript_parser] PDF: %d chars from %d pages.", len(extracted), len(pages))
        return extracted
    except Exception as e:
        raise RuntimeError(f"PDF text extraction failed: {e}") from e


def _extract_from_image(file_bytes: bytes) -> str:
    """Run PaddleOCR on an image and spatially reconstruct text lines."""
    if ocr_engine is None:
        raise RuntimeError("PaddleOCR engine not initialized.")

    try:
        from PIL import Image
        import numpy as np
    except ImportError:
        raise RuntimeError("Pillow or numpy is not installed.")

    try:
        image = Image.open(io.BytesIO(file_bytes)).convert("RGB")
        img_array = np.array(image)
        
        # PaddleOCR expects BGR for optimal accuracy but RGB works. We will convert to BGR.
        img_array = img_array[:, :, ::-1]

        result = list(ocr_engine.predict(img_array))
        if not result or not result[0]:
            return ""

        res_dict = result[0]
        
        blocks = []
        for poly, text, score in zip(res_dict['rec_polys'], res_dict['rec_texts'], res_dict['rec_scores']):
            blocks.append([poly, (text, score)])
        
        # Parse blocks into sortable dicts
        lines = []
        for box, (text, conf) in blocks:
            # box = [[x1,y1], [x2,y2], [x3,y3], [x4,y4]]
            y = box[0][1]
            x = box[0][0]
            h = box[3][1] - box[0][1]
            lines.append({'text': text, 'x': x, 'y': y, 'h': h})
            
        # Sort by Y-coordinate
        lines.sort(key=lambda b: b['y'])
        
        reconstructed = []
        current_line = []
        current_y = None
        
        for b in lines:
            if current_y is None:
                current_y = b['y']
                current_line.append(b)
            else:
                # Group elements vertically if they overlap within 60% of the block height
                if abs(b['y'] - current_y) < (b['h'] * 0.60):
                    current_line.append(b)
                else:
                    current_line.sort(key=lambda item: item['x'])
                    reconstructed.append("  ".join([item['text'] for item in current_line]))
                    current_y = b['y']
                    current_line = [b]
                    
        if current_line:
            current_line.sort(key=lambda item: item['x'])
            reconstructed.append("  ".join([item['text'] for item in current_line]))
            
        text = "\n".join(reconstructed)
        logger.info("[transcript_parser] OCR: %d chars from image via PaddleOCR.", len(text))
        return text
    except Exception as e:
        raise RuntimeError(f"Image OCR failed: {e}") from e


# ---------------------------------------------------------------------------
# Text-cleaning helpers
# ---------------------------------------------------------------------------

def _clean_subject(raw: str) -> str:
    """Normalise a raw subject name extracted from OCR/PDF text."""
    cleaned = re.sub(r"^\d{3,5}\s+", "", raw)   # strip leading KOD numbers
    cleaned = cleaned.strip().strip(":-.,;|'`\"’‘").strip()  # trailing punctuation
    cleaned = re.sub(r"\s{2,}", " ", cleaned)
    return cleaned.title()
