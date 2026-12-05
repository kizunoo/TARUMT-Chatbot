import asyncio
import threading
from contextvars import ContextVar
from typing import Optional, Any
from langchain_chroma import Chroma
from langchain_huggingface import HuggingFaceEmbeddings

_embeddings:   Optional[HuggingFaceEmbeddings] = None
_vectorstore:  Optional[Chroma]                = None
_agent:        Optional[Any] = None   # CompiledStateGraph (primary)
_fallback_agent: Optional[Any] = None  # CompiledStateGraph (fallback)
_initialized  = False
_init_lock    = threading.Lock()

# ---------------------------------------------------------------------------
# Startup readiness sentinel
# ---------------------------------------------------------------------------
# Set by the lifespan after rag_engine.initialize() completes so that any
# endpoint which needs the RAG engine warm can `await startup_complete.wait()`
# instead of busy-polling _initialized.
startup_complete: asyncio.Event = asyncio.Event()


def mark_startup_complete() -> None:
    """Called once by the lifespan after all heavy singletons are ready."""
    startup_complete.set()

# ---------------------------------------------------------------------------
# Per-request security context
# ---------------------------------------------------------------------------
# ContextVar gives each async task (coroutine) its own isolated copy of this
# value, preventing race conditions / privilege escalation between concurrent
# requests. Set via current_user_role.set(role) before invoking the agent.
current_user_role: ContextVar[str] = ContextVar("current_user_role", default="guest")

# Re-index state
_reindex_lock  = threading.Lock()
_reindex_state = {
    "status":      "idle",
    "progress":    "",
    "error":       None,
    "started_at":  None,
    "finished_at": None,
}
