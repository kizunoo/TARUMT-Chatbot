"""
main.py
-------
FastAPI application entry point for the TARUMT Bot web app.

Start with:
    uvicorn main:app --reload --host 0.0.0.0 --port 8000
"""

import os
import asyncio
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse, ORJSONResponse
from dotenv import load_dotenv

load_dotenv(override=True)

from core.database.db_session import create_tables
from routers import auth_router, chat_router, admin_router
from routers.custom_api_router import custom_api_router
import core.graph as rag_engine
import core.state as state


# ---------------------------------------------------------------------------
# Lifespan: startup / shutdown
# ---------------------------------------------------------------------------
@asynccontextmanager
async def lifespan(app: FastAPI):
    """Runs setup on startup before serving any requests."""
    # 1. Create DB tables if they don't exist (fast, sync is fine here)
    create_tables()
    print("[Startup] Database tables ready.")

    # 2. Initialize RAG / Agentic engine in a thread-pool so the event loop
    #    is not blocked while HuggingFace embeddings + ChromaDB are loading.
    print("[Startup] Initializing Agentic RAG engine (this may take a moment)...")
    await asyncio.to_thread(rag_engine.initialize)
    print("[Startup] Agentic engine ready. Server is live.")

    # 3. Signal the startup_complete event so any endpoint awaiting readiness
    #    can proceed without polling _initialized.
    state.mark_startup_complete()

    yield  # Server runs here

    print("[Shutdown] Goodbye.")


# ---------------------------------------------------------------------------
# FastAPI app
# ---------------------------------------------------------------------------
app = FastAPI(
    title="TARUMT Bot API",
    description=(
        "Agentic AI university assistant with 3NF database, "
        "student-ID auth, multimodal file uploads, and JWT-secured chat history."
    ),
    version="3.0.0",
    lifespan=lifespan,
    # ORJSONResponse is ~2-5x faster than the stdlib JSONResponse for all
    # JSON-returning endpoints. StreamingResponse routes are unaffected.
    default_response_class=ORJSONResponse,
)

# ---------------------------------------------------------------------------
# Routers
# ---------------------------------------------------------------------------
app.include_router(auth_router.router)
app.include_router(chat_router.router)
app.include_router(admin_router.router)
app.include_router(custom_api_router, tags=["Custom Developer API"])

# ---------------------------------------------------------------------------
# Static files (frontend SPA)
# ---------------------------------------------------------------------------
STATIC_DIR = os.path.join(os.path.dirname(__file__), "static")
TEST_IMAGES_DIR = os.path.join(os.path.dirname(__file__), "test_images")
app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")
if os.path.exists(TEST_IMAGES_DIR):
    app.mount("/test_images", StaticFiles(directory=TEST_IMAGES_DIR), name="test_images")



@app.get("/", include_in_schema=False)
def serve_index():
    """Serves the frontend SPA."""
    return FileResponse(os.path.join(STATIC_DIR, "index.html"))


# ---------------------------------------------------------------------------
# Health check
# ---------------------------------------------------------------------------
@app.get("/health")
def health():
    indexed = 0
    try:
        vs = state._vectorstore
        if vs:
            indexed = vs._collection.count()
    except Exception:
        pass
    return {
        "status":          "ok",
        "rag_initialized": state._initialized,
        "indexed_chunks":  indexed,
    }
