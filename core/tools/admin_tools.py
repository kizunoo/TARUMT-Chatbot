"""
core/tools/admin_tools.py
--------------------------
Admin-only LangGraph tools for the main chat agent.

Security model:
  Role is read from `core.state.current_user_role` — a ContextVar set by the
  chat router before each agent invocation.  Because ContextVar values are
  isolated per async task, there is zero risk of cross-request privilege
  escalation even under heavy concurrent load.
"""

import os
import logging
from langchain_core.tools import tool
from langchain_core.messages import SystemMessage, HumanMessage
from langchain_openai import ChatOpenAI

logger = logging.getLogger("admin_tools")

MAX_CORPUS_CHARS = 60_000   # guard against hitting LLM context limits


@tool
def analyze_global_chat_logs(analysis_prompt: str) -> str:
    """
    Performs an AI-powered analysis of ALL student chat conversations in the
    database and returns a structured markdown report.

    Use this tool when the admin requests insights such as:
    - "What are the top 5 most frequently asked questions?"
    - "Identify knowledge gaps in the bot's responses."
    - "Summarise each student's session."
    - "Break down topics by category."

    This tool is ONLY available to administrators. Non-admin callers receive
    an access-denied error.

    Args:
        analysis_prompt: The admin's exact analysis question or instruction.
    """
    # ── Security gate ──────────────────────────────────────────────────────
    # Read the per-request role from the ContextVar set in graph.py.
    # This is isolated per async task — no global mutation, no race condition.
    from core.state import current_user_role
    role = current_user_role.get()
    if role != "admin":
        return (
            "Access Denied: Only administrators can run global chat analytics. "
            "Please contact your system administrator if you believe this is an error."
        )

    # ── Fetch corpus from DB ───────────────────────────────────────────────
    try:
        from core.database.db_session import SessionLocal
        from core.database.models import User, ChatSession, ChatMessage

        db = SessionLocal()
        try:
            students = (
                db.query(User)
                .filter(User.is_admin == False)  # noqa: E712
                .order_by(User.student_id)
                .all()
            )

            corpus_lines: list[str] = []
            total_msgs = 0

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

                user_lines = [
                    f"\n=== Student: {student.student_name} ({student.student_id}) ==="
                ]
                for m in raw_msgs:
                    prefix = "USER" if m.role == "user" else "BOT"
                    user_lines.append(f"[{prefix}]: {m.content[:500]}")
                    total_msgs += 1

                block = "\n".join(user_lines)
                current_length = len("\n".join(corpus_lines))
                if current_length + len(block) > MAX_CORPUS_CHARS:
                    corpus_lines.append(
                        "\n[... remaining conversations truncated to fit context limit ...]"
                    )
                    break
                corpus_lines.append(block)

        finally:
            db.close()

    except Exception as e:
        logger.error("analyze_global_chat_logs DB fetch error: %s", e)
        return "Analysis failed: could not retrieve conversation data from the database."

    if not corpus_lines:
        return "No student conversations found to analyse. Ask students to start chatting first!"

    conversation_text = "\n".join(corpus_lines)

    # ── LLM Analysis ──────────────────────────────────────────────────────
    system_content = (
        "You are an expert data analyst reviewing a corpus of student chat conversations "
        "from the TAR UMT (Tunku Abdul Rahman University of Management and Technology) student assistant bot. "
        "Your job is to analyse these conversations and answer the admin's question precisely.\n"
        "CRITICAL RULES:\n"
        "- Honour the exact count the admin requests (e.g. 'top 6' means exactly 6 items — no more, no less).\n"
        "- Do NOT append suggestions, disclaimers, or filler phrases.\n"
        "- Output clean, structured markdown (numbered lists, bold headers where useful).\n"
        "- Base your analysis ONLY on the conversation data provided; do not hallucinate.\n"
        "- If there is insufficient data to fulfil the request, say so clearly and concisely."
    )

    human_content = (
        f"ADMIN ANALYSIS REQUEST:\n{analysis_prompt}\n\n"
        f"--- CONVERSATION DATA ---\n{conversation_text}"
    )

    messages = [
        SystemMessage(content=system_content),
        HumanMessage(content=human_content),
    ]

    # Primary LLM
    try:
        llm = ChatOpenAI(
            model="meta-llama/llama-3.3-70b-instruct",
            openai_api_key=os.environ.get("OPENROUTER_API_KEY", ""),
            openai_api_base="https://openrouter.ai/api/v1",
            temperature=0.2,
            max_retries=2,
        )
        resp = llm.invoke(messages)
        content = resp.content
        if isinstance(content, list):
            return "".join(
                p.get("text", "") if isinstance(p, dict) else str(p) for p in content
            )
        return str(content) if content else "No analysis could be generated."

    except Exception as primary_err:
        logger.warning(
            "analyze_global_chat_logs primary LLM failed: %s — trying fallback.", primary_err
        )

    # Fallback LLM
    try:
        fallback_llm = ChatOpenAI(
            model="meta-llama/llama-3.1-8b-instruct",
            openai_api_key=os.environ.get("OPENROUTER_API_KEY", ""),
            openai_api_base="https://openrouter.ai/api/v1",
            temperature=0.2,
            max_retries=2,
        )
        resp = fallback_llm.invoke(messages)
        content = resp.content
        if isinstance(content, list):
            return "".join(
                p.get("text", "") if isinstance(p, dict) else str(p) for p in content
            )
        return str(content) if content else "No analysis could be generated."

    except Exception as fallback_err:
        logger.error(
            "analyze_global_chat_logs fallback LLM also failed: %s", fallback_err
        )
        return "Analysis failed. Please try again in a moment."
