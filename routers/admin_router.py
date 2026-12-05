"""
routers/admin_router.py
-----------------------
Admin-only endpoints (requires is_admin == True):
  GET  /admin/users                       — list all students with message counts
  GET  /admin/stats                       — system statistics
  POST /admin/reindex                     — trigger knowledge-base re-index
  GET  /admin/reindex/status              — check re-index job progress
  GET  /admin/conversations               — export all student chat messages grouped by user
  POST /admin/analyze                     — AI-powered analysis of conversation corpus
  GET  /admin/users/{student_id}/chats    — fetch a single student's full chat log
"""

from fastapi import APIRouter, Depends
from sqlalchemy import func
from sqlalchemy.orm import Session

from core.database.db_session import get_db
from core.database.models import (
    User, ChatHistory, ChatMessage, ChatSession,
    AdminUserResponse, SystemStats,
    UserConversation, ConversationMessage, AnalyzeRequest, AnalyzeResponse,
)
from auth import require_admin
import core.graph as rag_engine
import core.state as state

router = APIRouter(prefix="/admin", tags=["Admin"])


@router.get("/users", response_model=list[AdminUserResponse])
def list_users(
    db: Session = Depends(get_db),
    _: User = Depends(require_admin),
):
    """Returns all registered students with their total message counts."""
    users  = db.query(User).order_by(User.created_at.desc()).all()
    result = []
    for u in users:
        message_count = db.query(func.count(ChatHistory.id)).filter(
            ChatHistory.student_id == u.student_id
        ).scalar() or 0

        result.append(
            AdminUserResponse(
                student_id    = u.student_id,
                student_name  = u.student_name,
                is_admin      = u.is_admin,
                created_at    = u.created_at,
                message_count = message_count,
            )
        )
    return result


@router.get("/stats", response_model=SystemStats)
def system_stats(
    db: Session = Depends(get_db),
    _: User = Depends(require_admin),
):
    """Returns high-level system statistics."""
    total_users    = db.query(func.count(User.student_id)).scalar() or 0
    total_messages = db.query(func.count(ChatHistory.id)).scalar() or 0

    indexed_chunks = 0
    try:
        vs = state._vectorstore
        if vs:
            indexed_chunks = vs._collection.count()
    except Exception:
        pass

    return SystemStats(
        total_users    = total_users,
        total_messages = total_messages,
        indexed_chunks = indexed_chunks,
        reindex_status = state._reindex_state["status"],
    )


@router.post("/reindex")
def trigger_reindex(_: User = Depends(require_admin)):
    """
    Starts a background re-index of the knowledge base.
    Returns immediately; poll /admin/reindex/status for progress.
    """
    started = rag_engine.trigger_reindex()
    if not started:
        return {"detail": "Re-index already running.", "status": "running"}
    return {"detail": "Re-index started.", "status": "running"}


@router.get("/reindex/status")
def reindex_status(_: User = Depends(require_admin)):
    """Returns the current progress of the background re-index job."""
    return rag_engine.get_reindex_status()


@router.get("/conversations", response_model=list[UserConversation])
def get_all_conversations(
    db: Session = Depends(get_db),
    _: User = Depends(require_admin),
):
    """
    Returns every student's chat messages grouped by user.
    Only non-admin users are included. Messages are ordered oldest-first.
    Reads from chat_messages (session-scoped history) for complete coverage.
    """
    students = (
        db.query(User)
        .filter(User.is_admin == False)  # noqa: E712
        .order_by(User.student_id)
        .all()
    )

    result: list[UserConversation] = []
    for student in students:
        # Collect all ChatMessage rows for this student across all sessions
        raw_msgs = (
            db.query(ChatMessage)
            .join(ChatSession, ChatMessage.session_id == ChatSession.id)
            .filter(ChatSession.student_id == student.student_id)
            .order_by(ChatMessage.created_at)
            .all()
        )

        if not raw_msgs:
            continue

        messages = [
            ConversationMessage(
                role      = m.role,
                content   = m.content,
                timestamp = m.created_at,
            )
            for m in raw_msgs
        ]

        result.append(
            UserConversation(
                student_id   = student.student_id,
                student_name = student.student_name,
                messages     = messages,
            )
        )

    return result


@router.post("/analyze", response_model=AnalyzeResponse)
def analyze_conversations(
    payload: AnalyzeRequest,
    db: Session = Depends(get_db),
    _: User = Depends(require_admin),
):
    """
    Accepts an admin analysis prompt and runs it against all student conversations.
    The LLM honours the exact count requested (e.g. 'top 6' returns exactly 6).
    No RAG tools are used — pure LLM analysis of the conversation corpus.
    """
    # Build a compact plain-text representation of all conversations
    students = (
        db.query(User)
        .filter(User.is_admin == False)  # noqa: E712
        .order_by(User.student_id)
        .all()
    )

    corpus_lines: list[str] = []
    total_msgs = 0
    MAX_CORPUS_CHARS = 60_000   # guard against hitting LLM context limits

    for student in students:
        raw_msgs = (
            db.query(ChatMessage)
            .join(ChatSession, ChatMessage.session_id == ChatSession.id)
            .filter(ChatSession.student_id == student.student_id)
            .order_by(ChatMessage.created_at)
            .all()
        )
        if not raw_msgs:
            continue

        user_lines = [f"\n=== Student: {student.student_name} ({student.student_id}) ==="]
        for m in raw_msgs:
            prefix = "USER" if m.role == "user" else "BOT"
            user_lines.append(f"[{prefix}]: {m.content[:500]}")
            total_msgs += 1

        block = "\n".join(user_lines)
        if len("\n".join(corpus_lines)) + len(block) > MAX_CORPUS_CHARS:
            corpus_lines.append(
                "\n[... remaining conversations truncated to fit context limit ...]"
            )
            break
        corpus_lines.append(block)

    if not corpus_lines:
        return AnalyzeResponse(result="No student conversations found to analyse.")

    conversation_text = "\n".join(corpus_lines)
    result = rag_engine.analyze_conversations(
        admin_prompt      = payload.prompt,
        conversation_text = conversation_text,
    )
    return AnalyzeResponse(result=result)


@router.get("/users/{student_id}/chats", response_model=list[ConversationMessage])
def get_student_chat_log(
    student_id: str,
    db: Session = Depends(get_db),
    admin: User = Depends(require_admin),
):
    """
    Returns the full chronological chat history for a single student.
    Messages are sourced from chat_messages (session-scoped) for completeness.
    Only accessible to admins.
    """
    # Verify target student exists
    student = db.query(User).filter(User.student_id == student_id).first()
    if student is None:
        from fastapi import HTTPException, status
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Student '{student_id}' not found.",
        )

    raw_msgs = (
        db.query(ChatMessage)
        .join(ChatSession, ChatMessage.session_id == ChatSession.id)
        .filter(ChatSession.student_id == student_id)
        .order_by(ChatMessage.created_at)
        .all()
    )

    return [
        ConversationMessage(
            role      = m.role,
            content   = m.content,
            timestamp = m.created_at,
        )
        for m in raw_msgs
    ]
