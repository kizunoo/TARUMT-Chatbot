"""
routers/chat_router.py
----------------------
Chat endpoints:
  POST   /api/chat             — send a question, get a streaming SSE answer
  POST   /api/chat/stream      — alias / primary streaming endpoint
  GET    /api/chat/history     — fetch the logged-in student's full linear chat history
  NOTE   /api/chat/upload      — removed; transcript OCR is now handled client-side via Tesseract.js

All inbound user messages and outbound AI responses are persisted to the
`chat_history` table as distinct chronological rows keyed by `student_id`.
Raw tool / DB outputs are NEVER returned directly — the LLM always formats them.
"""

import io
import os
import asyncio
import base64
import json
import requests as http_requests
import datetime
import logging
from typing import AsyncGenerator, Optional, List

from fastapi import APIRouter, Depends, HTTPException, status, UploadFile, File, BackgroundTasks
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session

from core.database.db_session import get_db
from core.database.models import (
    User, ChatHistory, ChatHistoryItem,
    ChatSession, ChatMessage, SessionResponse, MessageResponse,
    ChatRequest, ChatResponse, UploadResponse,
)
from auth import get_current_user_optional, get_current_user
import core.graph as rag_engine

logger = logging.getLogger("chat_router")

router = APIRouter(prefix="/api", tags=["Chat"])

# ---------------------------------------------------------------------------
# MIME type mapping for Gemini Vision uploads
# ---------------------------------------------------------------------------
ALLOWED_MIME_TYPES = {
    "image/jpeg":      "image/jpeg",
    "image/jpg":       "image/jpeg",
    "image/png":       "image/png",
    "image/webp":      "image/webp",
    "application/pdf": "application/pdf",
}

ALLOWED_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp", ".pdf"}


# ---------------------------------------------------------------------------
# Context helpers
# ---------------------------------------------------------------------------

def generate_welcome_message(user: User) -> str:
    """Generates a personalized welcome message based on the student's profile."""
    name    = user.student_name or user.student_id
    welcome = f"Hello {name}! 👋 Welcome back to the TAR UMT Student Assistant."

    # Birthday check
    if user.birthday:
        try:
            today = datetime.datetime.utcnow().strftime("%m-%d")
            if today in user.birthday:
                welcome = (
                    f"🎉 **Happy Birthday, {name}!** 🎂\n\n"
                    "Welcome back to the TAR UMT Student Assistant! Wishing you a fantastic day ahead!"
                )
        except Exception:
            pass

    # Personalized details
    parts = []
    if user.interested_campus:
        parts.append(f"interested in our **{user.interested_campus}** campus")
    if user.faculty_interest and user.faculty_interest != "Other":
        parts.append(f"exploring programmes in the **{user.faculty_interest}** faculty")
    if user.academic_level and user.academic_level != "Other":
        parts.append(f"considering a **{user.academic_level}** study level")

    if parts:
        welcome += "\n\nI have updated my search context with your preferences. Since you are "
        if len(parts) == 1:
            welcome += parts[0]
        elif len(parts) == 2:
            welcome += f"{parts[0]} and {parts[1]}"
        else:
            welcome += f"{', '.join(parts[:-1])}, and {parts[-1]}"
        welcome += ", I'll prioritize relevant details in my answers."

    if user.is_student:
        welcome += "\n\nAs a current student, you can ask me about exams, timetables, soft skills points, or campus facilities."
    else:
        welcome += "\n\nAs a prospective student, feel free to ask about intakes, entry requirements, fees, or scholarships!"

    return welcome


def generate_user_profile_context(user: User) -> str:
    """Constructs a prompt context block describing the student's profile."""
    if not user:
        return ""
    status_str = "Current Student" if user.is_student else "Prospective Student"
    ctx = (
        f"Student Profile of the user you are talking to:\n"
        f"- Student ID: {user.student_id}\n"
        f"- Name: {user.student_name}\n"
        f"- Status: {status_str}\n"
    )
    if user.birthday:
        ctx += f"- Birthday: {user.birthday}\n"
    if user.interested_campus:
        ctx += f"- Interested Campus: {user.interested_campus}\n"
    if user.faculty_interest:
        ctx += f"- Faculty of Interest: {user.faculty_interest}\n"
    if user.academic_level:
        ctx += f"- Academic Level: {user.academic_level}\n"
    return ctx


def build_admin_student_roster(db: Session) -> str:
    """
    Queries all student accounts and formats them into a compact structured
    block that the LLM can use to answer any admin query about students.
    """
    students = db.query(User).filter(User.is_admin == False).order_by(User.student_id).all()  # noqa: E712
    if not students:
        return "No student records found in the database."

    lines = [f"STUDENT DATABASE ROSTER ({len(students)} students):\n"]
    for s in students:
        try:
            subjects     = json.loads(s.current_subjects or "[]") if s.current_subjects else []
            subjects_str = ", ".join(subjects) if subjects else "Not enrolled"
        except Exception:
            subjects_str = s.current_subjects or "Not enrolled"
        try:
            history  = json.loads(s.fees_history or "[]") if s.fees_history else []
            hist_str = " | ".join(
                f"{h.get('semester','?')}: RM{h.get('amount',0):.0f} ({h.get('status','?')})"
                for h in history
            )
        except Exception:
            hist_str = "No records"

        lines.append(
            f"- ID: {s.student_id} | Name: {s.student_name} | Phone: {s.phone_number}\n"
            f"  Faculty: {s.faculty_interest or 'N/A'} | Campus: {s.interested_campus or 'N/A'}\n"
            f"  Year {s.academic_year}, Sem {s.current_semester} | "
            f"Fees: RM{s.semester_fees:.2f} | "
            f"Outstanding: {'YES' if s.fees_outstanding else 'NO'}\n"
            f"  Subjects: {subjects_str}\n"
            f"  Payment History: {hist_str}\n"
            f"  Address: {s.home_address or 'N/A'} | Birthday: {s.birthday or 'N/A'}\n"
        )
    return "\n".join(lines)


def _build_user_context(user: Optional[User], db: Session = None) -> tuple:
    """Returns (user_role, user_context) tuple for the privacy-aware RAG prompt."""
    if not user:
        return "guest", "Unauthenticated Guest"

    role = "admin" if user.is_admin else "user"

    if user.is_admin:
        base = f"Administrator: {user.student_name} ({user.student_id}) — full database access granted"
        if db is not None:
            roster = build_admin_student_roster(db)
            ctx    = f"{base}\n\n{roster}"
        else:
            ctx = base
    else:
        ctx = (
            f"Student ID: {user.student_id}\n"
            f"Name: {user.student_name}\n"
            f"Academic Year: {getattr(user, 'academic_year', 'N/A')}, "
            f"Semester: {getattr(user, 'current_semester', 'N/A')}\n"
            f"Semester Fees: RM{getattr(user, 'semester_fees', 0.0):.2f}\n"
            f"Fees Outstanding: {'YES — Payment Overdue' if getattr(user, 'fees_outstanding', False) else 'NO — Fully Paid'}\n"
            f"Payment History: {getattr(user, 'fees_history', 'None') or 'No records'}\n"
            f"Enrolled Subjects: {getattr(user, 'current_subjects', 'None') or 'Not enrolled'}\n"
            f"Phone: {getattr(user, 'phone_number', 'N/A')} | "
            f"Address: {getattr(user, 'home_address', 'N/A') or 'Not provided'}"
        )
    return role, ctx


def _persist_chat_pair(
    db: Session, student_id: str,
    user_message: str, assistant_message: str,
    session_id: Optional[int] = None,
) -> int:
    """
    Commits the user's question and the AI's answer as two separate rows
    in the chat_messages table. If session_id is missing, creates a new ChatSession.
    Returns the active session_id.
    """
    now = datetime.datetime.utcnow()
    
    if not session_id:
        # Generate a brief title from the first question
        title = user_message[:40] + ("..." if len(user_message) > 40 else "")
        new_session = ChatSession(student_id=student_id, title=title, created_at=now)
        db.add(new_session)
        db.flush()
        session_id = new_session.id

    db.add(ChatMessage(
        session_id=session_id, role="user",
        content=user_message, created_at=now,
    ))
    db.add(ChatMessage(
        session_id=session_id, role="assistant",
        content=assistant_message,
        created_at=now + datetime.timedelta(milliseconds=1),
    ))
    db.commit()
    return session_id


# ---------------------------------------------------------------------------
# Sessions API
# ---------------------------------------------------------------------------

@router.get("/sessions", response_model=List[SessionResponse])
def get_sessions(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Returns all chat threads for the authenticated student."""
    sessions = (
        db.query(ChatSession)
        .filter(ChatSession.student_id == current_user.student_id)
        .order_by(ChatSession.created_at.desc())
        .all()
    )
    return sessions

@router.get("/sessions/{session_id}", response_model=List[MessageResponse])
def get_session_messages(
    session_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Returns all messages in a specific chat thread."""
    session = db.query(ChatSession).filter(
        ChatSession.id == session_id,
        ChatSession.student_id == current_user.student_id
    ).first()
    if not session:
        raise HTTPException(status_code=404, detail="Session not found.")
    
    msgs = db.query(ChatMessage).filter(ChatMessage.session_id == session_id).order_by(ChatMessage.created_at).all()
    return [MessageResponse.from_orm_message(m) for m in msgs]

@router.delete("/sessions/{session_id}")
def delete_session(
    session_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Deletes a specific chat thread."""
    session = db.query(ChatSession).filter(
        ChatSession.id == session_id,
        ChatSession.student_id == current_user.student_id
    ).first()
    if not session:
        raise HTTPException(status_code=404, detail="Session not found.")
    db.delete(session)
    db.commit()
    return {"status": "success"}


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _encode_image_to_base64(file_bytes: bytes) -> str:
    """Encode raw file bytes to a base64 string for the OpenRouter vision payload."""
    return base64.b64encode(file_bytes).decode("utf-8")


# ---------------------------------------------------------------------------
# POST /api/chat/upload — multimodal transcript OCR via OpenRouter Vision
# ---------------------------------------------------------------------------

@router.post("/chat/upload", response_model=UploadResponse)
async def upload_transcript(
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """
    Accepts an uploaded SPM / O-Level / A-Level result slip (JPG, PNG, PDF).
    Sends the image to OpenRouter's vision endpoint to extract subject names and grades.
    """
    from dotenv import load_dotenv
    load_dotenv(override=True)

    filename  = (file.filename or "").lower()
    extension = os.path.splitext(filename)[1]
    if extension not in ALLOWED_EXTENSIONS:
        raise HTTPException(
            status_code=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
            detail=f"Unsupported file type '{extension}'. Allowed: {', '.join(ALLOWED_EXTENSIONS)}",
        )

    file_bytes = await file.read()
    if len(file_bytes) == 0:
        raise HTTPException(status_code=400, detail="Uploaded file is empty.")
    if len(file_bytes) > 10 * 1024 * 1024:
        raise HTTPException(status_code=413, detail="File too large (max 10 MB).")

    content_type = file.content_type or ""
    mime_type    = ALLOWED_MIME_TYPES.get(content_type.lower())
    if not mime_type:
        ext_map = {
            ".jpg": "image/jpeg", ".jpeg": "image/jpeg",
            ".png": "image/png",  ".webp": "image/webp",
            ".pdf": "application/pdf",
        }
        mime_type = ext_map.get(extension, "application/octet-stream")

    try:
        openrouter_key = os.getenv("OPENROUTER_API_KEY", "")
        if not openrouter_key:
            raise HTTPException(status_code=500, detail="OPENROUTER_API_KEY is not configured.")

        image_b64 = _encode_image_to_base64(file_bytes)
        data_url  = f"data:{mime_type};base64,{image_b64}"

        extraction_prompt = (
            "You are an academic document parser. "
            "The attached document is a Malaysian examination result slip "
            "(SPM, O-Level, or A-Level). "
            "Extract ALL subjects and their corresponding grades. "
            "Return the result ONLY as a structured JSON array like this:\n"
            '[{"subject": "Mathematics", "grade": "A+"}, {"subject": "Physics", "grade": "B"}]\n'
            "Do NOT include any explanation or markdown — output raw JSON only. "
            "If you cannot read the document or it is not an exam result, "
            'return {"error": "Could not extract grades from the document."}.'
        )

        payload = {
            "model": "nvidia/nemotron-nano-12b-v2-vl:free",
            "messages": [
                {
                    "role": "user",
                    "content": [
                        {"type": "text", "text": extraction_prompt},
                        {"type": "image_url", "image_url": {"url": data_url}},
                    ],
                }
            ],
            "temperature": 0.0,
        }

        headers = {
            "Authorization": f"Bearer {openrouter_key}",
            "Content-Type":  "application/json",
            "HTTP-Referer":  "https://tarumt-bot.local",
            "X-Title":       "TARUMT Student Bot",
        }

        resp = http_requests.post(
            "https://openrouter.ai/api/v1/chat/completions",
            headers=headers,
            json=payload,
            timeout=60,
        )
        resp.raise_for_status()

        resp_data = resp.json()
        if "error" in resp_data:
            err_msg = resp_data["error"].get("message", "Unknown error from OpenRouter API")
            raise HTTPException(status_code=422, detail=f"AI Vision Model Error: {err_msg}")

        raw_text = resp_data["choices"][0]["message"]["content"].strip()
        logger.info("OpenRouter vision raw response: %s", raw_text[:300])

        import re
        # Find JSON array using regex in case the model wraps it in markdown or other text
        match = re.search(r"\[.*\]", raw_text, re.DOTALL)
        if match:
            json_str = match.group(0)
        else:
            json_str = raw_text

        try:
            parsed = json.loads(json_str)
        except json.JSONDecodeError:
            # The model failed to output valid JSON, probably refused the request or hallucinated
            raise HTTPException(status_code=422, detail="AI could not parse the document. Please try a clearer image.")

        if isinstance(parsed, dict) and "error" in parsed:
            raise HTTPException(status_code=422, detail=parsed["error"])

        lines          = [f"- {item['subject']}: {item['grade']}" for item in parsed]
        extracted_text = "Uploaded Examination Results:\n" + "\n".join(lines)

        return UploadResponse(
            extracted_grades=extracted_text,
            summary_message=(
                f"✅ Transcript scanned! "
                f"I found **{len(parsed)} subjects**. "
                "You can now ask me about eligible courses or scholarships."
            ),
        )

    except json.JSONDecodeError as e:
        logger.error("OpenRouter vision returned non-JSON: %s", e)
        raise HTTPException(
            status_code=500,
            detail="The AI could not parse the document into structured grades. Please try a clearer image.",
        )
    except HTTPException:
        raise
    except http_requests.HTTPError as e:
        logger.error("OpenRouter HTTP error: %s — %s", e, getattr(e.response, 'text', ''))
        raise HTTPException(status_code=502, detail=f"OpenRouter vision API error: {e}")
    except Exception as e:
        logger.error("Upload processing error: %s", e)
        raise HTTPException(status_code=500, detail=f"Upload processing failed: {str(e)}")


# ---------------------------------------------------------------------------
# Streaming chat endpoint  (POST /api/chat/stream)
@router.post("/chat/stream")
async def chat_stream(
    payload: ChatRequest,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
    current_user: Optional[User] = Depends(get_current_user_optional),
):
    """
    Primary chat endpoint. Emits Server-Sent Events (SSE):
      data: <token>          — one or more text chunks
      data: [DONE] <json>    — final event with metadata

    For authenticated students:
      - Chat history is loaded from the `chat_history` table.
      - Both the user prompt and AI answer are persisted as separate DB rows.
    For guests:
      - History is passed in the request payload (client-side only; not persisted).
    """
    # ------------------------------------------------------------------
    # 1. Build history tuples from DB (authenticated) or payload (guest)
    # ------------------------------------------------------------------
    history_tuples: List[tuple] = []

    if current_user and payload.session_id:
        past = (
            db.query(ChatMessage)
            .join(ChatSession)
            .filter(
                ChatMessage.session_id == payload.session_id,
                ChatSession.student_id == current_user.student_id
            )
            .order_by(ChatMessage.created_at)
            .all()
        )
        pending_human = None
        for row in past:
            if row.role == "user":
                pending_human = row.content
            elif row.role == "assistant" and pending_human is not None:
                history_tuples.append((pending_human, row.content))
                pending_human = None
    else:
        if payload.history:
            pending_human = None
            for m in payload.history:
                if m.role == "user":
                    pending_human = m.content
                elif m.role == "assistant" and pending_human is not None:
                    history_tuples.append((pending_human, m.content))
                    pending_human = None

    # ------------------------------------------------------------------
    # 2. Build the question — append attached transcript context if present
    # ------------------------------------------------------------------
    question = payload.question
    if payload.attached_context:
        question = (
            f"{question}\n\n"
            f"--- SYSTEM INSTRUCTIONS ---\n"
            f"The user has uploaded a document/image containing the following text.\n"
            f"CRITICAL LANGUAGE RULE: You MUST analyze the language of the user's prompt (the text before these instructions) and respond EXACTLY in that language. If the user's prompt is in English, you MUST reply in English. Do NOT let the language of the attached text influence your response language.\n"
            f"CRITICAL INSTRUCTION ON INTENT:\n"
            f"- If the user asks for advice or a general question like 'what can I do with these results', act as an academic advisor and proactively summarize the specific courses, foundation tracks, and scholarships they qualify for based on the text below.\n"
            f"- HOWEVER, if the user explicitly asks to read, transcribe, or see the raw results/grades on the image (e.g., 'what results are written on it', 'what did I get', 'what are the grades'), you MUST simply list the subjects and grades extracted below WITHOUT jumping into course recommendations.\n\n"
            f"<ATTACHED_DOCUMENT_TEXT>\n"
            f"{payload.attached_context}\n"
            f"</ATTACHED_DOCUMENT_TEXT>"
        )

    # ------------------------------------------------------------------
    # 3. SSE generator
    # ------------------------------------------------------------------
    # Shared mutable container: the generator writes the captured answer and
    # resolved session_id into this dict; the background DB-persist task reads
    # from it after the full response body is delivered to the client.
    _capture: dict = {"answer": "", "session_id": payload.session_id}

    async def event_stream() -> AsyncGenerator[str, None]:
        SENTINEL_PREFIX = "\x00SOURCES\x00"
        full_answer = ""
        sources: List[str] = []

        try:
            user_context_str    = generate_user_profile_context(current_user) if current_user else ""
            user_role, user_ctx = _build_user_context(current_user, db)

            async for chunk in rag_engine.astream_answer(
                question, history_tuples,
                user_profile_context = user_context_str,
                user_context         = user_ctx,
                user_role            = user_role,
                avatar_mode          = payload.avatar_mode,
            ):
                # Sentinel payload from astream_answer (sources + full answer)
                if chunk.startswith(SENTINEL_PREFIX):
                    try:
                        SENTINEL_SUFFIX = "\x00END\x00"
                        raw = chunk[len(SENTINEL_PREFIX):]
                        if raw.endswith(SENTINEL_SUFFIX):
                            raw = raw[: -len(SENTINEL_SUFFIX)]
                        meta        = json.loads(raw)
                        full_answer = meta.get("answer", full_answer)
                        sources     = meta.get("sources", sources)
                    except Exception as parse_err:
                        logger.warning("Sentinel parse error: %s", parse_err)
                    continue

                # Emit token as SSE — escape newlines inside the data field
                safe = chunk.replace("\n", "\\n")
                yield f"data: {safe}\n\n"

        except Exception as e:
            yield f"data: [ERROR] {str(e)}\n\n"
            return

        # Populate shared capture for the background persist task.
        # This runs BEFORE [DONE] is emitted, so session_id resolution
        # (which may create a new ChatSession) can still happen here.
        if current_user and full_answer:
            resolved_sid = await asyncio.to_thread(
                _persist_chat_pair,
                db, current_user.student_id,
                question, full_answer,
                payload.session_id,
            )
            _capture["session_id"] = resolved_sid
            _capture["answer"]     = full_answer
        else:
            _capture["session_id"] = payload.session_id

        # Final SSE event — emitted immediately after persist schedules.
        done_payload = json.dumps({"sources": sources, "session_id": _capture["session_id"]})
        yield f"data: [DONE] {done_payload}\n\n"

    return StreamingResponse(
        event_stream(),
        media_type="text/event-stream",
        headers={
            "Cache-Control":    "no-cache",
            "X-Accel-Buffering": "no",
        },
    )


# ---------------------------------------------------------------------------
# Non-streaming chat endpoint  (POST /api/chat)
# ---------------------------------------------------------------------------

@router.post("/chat", response_model=ChatResponse)
async def chat(
    payload: ChatRequest,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
    current_user: Optional[User] = Depends(get_current_user_optional),
):
    """
    Non-streaming chat.  Useful for testing / low-latency scenarios.
    Follows the same history + persistence logic as /api/chat/stream.
    The DB persist is offloaded to a BackgroundTask so the JSON response
    is returned before the commit completes.
    """
    history_tuples: List[tuple] = []

    if current_user and payload.session_id:
        past = (
            db.query(ChatMessage)
            .join(ChatSession)
            .filter(
                ChatMessage.session_id == payload.session_id,
                ChatSession.student_id == current_user.student_id
            )
            .order_by(ChatMessage.created_at)
            .all()
        )
        pending_human = None
        for row in past:
            if row.role == "user":
                pending_human = row.content
            elif row.role == "assistant" and pending_human is not None:
                history_tuples.append((pending_human, row.content))
                pending_human = None
    else:
        if payload.history:
            pending_human = None
            for m in payload.history:
                if m.role == "user":
                    pending_human = m.content
                elif m.role == "assistant" and pending_human is not None:
                    history_tuples.append((pending_human, m.content))
                    pending_human = None

    question = payload.question
    if payload.attached_context:
        question = (
            f"{question}\n\n"
            f"--- SYSTEM INSTRUCTIONS ---\n"
            f"The user has uploaded a document/image containing the following text.\n"
            f"CRITICAL LANGUAGE RULE: You MUST analyze the language of the user's prompt (the text before these instructions) and respond EXACTLY in that language. If the user's prompt is in English, you MUST reply in English. Do NOT let the language of the attached text influence your response language.\n"
            f"CRITICAL INSTRUCTION ON INTENT:\n"
            f"- If the user asks for advice or a general question like 'what can I do with these results', act as an academic advisor and proactively summarize the specific courses, foundation tracks, and scholarships they qualify for based on the text below.\n"
            f"- HOWEVER, if the user explicitly asks to read, transcribe, or see the raw results/grades on the image (e.g., 'what results are written on it', 'what did I get', 'what are the grades'), you MUST simply list the subjects and grades extracted below WITHOUT jumping into course recommendations.\n\n"
            f"<ATTACHED_DOCUMENT_TEXT>\n"
            f"{payload.attached_context}\n"
            f"</ATTACHED_DOCUMENT_TEXT>"
        )

    user_context_str    = generate_user_profile_context(current_user) if current_user else ""
    user_role, user_ctx = _build_user_context(current_user, db)

    # Run the synchronous LLM call in a thread so the event loop isn't blocked.
    result = await asyncio.to_thread(
        rag_engine.get_answer,
        question, history_tuples,
        user_context_str, user_ctx, user_role, payload.avatar_mode,
    )
    answer  = result["answer"]
    sources = result["sources"]

    # Return the answer to the client immediately; persist the chat pair as a
    # background task so the JSON response is not delayed by the DB commit.
    if current_user and answer:
        background_tasks.add_task(
            _persist_chat_pair,
            db, current_user.student_id,
            question, answer,
            payload.session_id,
        )

    return ChatResponse(answer=answer, sources=sources, session_id=payload.session_id)
