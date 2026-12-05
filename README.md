# TAR UMT Student Assistant Chatbot (Unofficial)

An agentic, privacy-aware, multi-tiered Retrieval-Augmented Generation (RAG) university assistant built for **Tunku Abdul Rahman University of Management and Technology (TAR UMT)**.

It combines **LangGraph (ReAct)**, **ChromaDB**, a **3NF SQLite** relational database, **zero-token local OCR** (`PaddleOCR` + `PyMuPDF`), live web scrapers, and an interactive **2D viseme-animated voice avatar**.

---

## Key Features

- **Agentic RAG & Tool Routing**: Powered by LangGraph (`create_react_agent`) with automatic fallback between **Meta LLaMA 3.3 70B** (via OpenRouter) and **Meta LLaMA 3.1 8B Instant** (via Groq).
- **Semantic Knowledge Base**: Indexes TAR UMT handbooks, fee guides, intake schedules, scholarships, and faculty brochures into **ChromaDB** using `sentence-transformers/all-MiniLM-L6-v2` embeddings.
- **Zero-Token Transcript & Grade Evaluation**:
  - `POST /api/v1/scan-results` runs local **PaddleOCR** / **PyMuPDF** + regex grade extraction and cross-references **122 programs** and **merit scholarships** without consuming LLM tokens.
  - Supports **SPM**, **O-Level**, **STPM**, and **A-Level** result slips.
- **Live Campus Data & Scraping**:
  - Real-time campus weather across all TAR UMT campuses (Kuala Lumpur, Perak, Pahang, Johor, Sabah, Penang) via OpenWeatherMap.
  - Live MUET examination updates, campus news/events, and DuckDuckGo fallback search.
- **Role-Based Access Control (RBAC) & Privacy**:
  - JWT authentication for students and administrators.
  - Context-isolated (`ContextVar`) read-only guardrails preventing prompt injection and cross-student data leaks.
  - Admin analytics (`analyze_global_chat_logs`) and `/admin/*` endpoints for system stats and knowledge-base re-indexing.
- **Multilingual & Interactive Voice Avatar**:
  - Enforces **Language Lock** (responds in the exact language/script of the user's current message).
  - Custom 12-viseme 2D avatar with continuous blinking and Web Speech API TTS synchronization.

---

## Tech Stack

| Layer | Technology |
| :--- | :--- |
| **Backend Framework** | FastAPI (`ORJSONResponse`, `lifespan` async init, `BackgroundTasks`, SSE streaming) |
| **Agentic Orchestration** | LangGraph (`create_react_agent`), LangChain Core |
| **LLMs** | Primary: `openrouter/free` (LLaMA 3.3 70B) · Fallback: Groq `llama-3.1-8b-instant` · Vision: `nvidia/nemotron-nano-12b-v2-vl:free` |
| **Vector Database** | ChromaDB (`chroma_db_v2`, cosine HNSW) + `sentence-transformers/all-MiniLM-L6-v2` |
| **Relational Database** | SQLite 3 (WAL mode, 3NF schema) via SQLAlchemy ORM |
| **Local OCR** | PaddleOCR + PyMuPDF (`fitz`) |
| **Frontend** | Vanilla ES6 Modules, Tailwind CSS, `marked.js`, Web Speech API |

---

## Project Structure

```text
tarumt_bot/
├── main.py                     # FastAPI entry point, lifespan init, static mount
├── auth.py                     # JWT authentication & password hashing
├── core/
│   ├── config.py               # Paths, embedding model, chunking constants
│   ├── graph.py                # LangGraph ReAct agent, RAG ingestion, SSE streaming
│   ├── state.py                # Shared singletons & ContextVar role isolation
│   ├── database/               # SQLAlchemy models & session management
│   ├── tools/                  # Academic, student, campus, scraping, & admin tools
│   └── utils/                  # Zero-token transcript_parser.py (PaddleOCR/PyMuPDF)
├── routers/
│   ├── auth_router.py          # /auth/register, /auth/login, /auth/me
│   ├── chat_router.py          # /api/chat/stream, /api/sessions, /api/chat/upload
│   ├── admin_router.py         # /admin/users, /admin/stats, /admin/reindex, /admin/analyze
│   └── custom_api_router.py    # /api/v1/scan-results, /api/v1/public/events, etc.
├── static/                     # Frontend SPA, CSS, viseme avatar images, JS modules
├── knowledge_base/             # Institutional PDFs & scraped .txt documents
└── docs/                       # Database ERD documentation
```

---

## Setup & Installation

### 1. Clone the repository
```bash
git clone https://github.com/<your-username>/tarumt_bot.git
cd tarumt_bot
```

### 2. Install dependencies
```bash
pip install fastapi uvicorn sqlalchemy orjson python-dotenv requests beautifulsoup4 \
  langchain-core langchain-community langchain-openai langchain-groq \
  langchain-huggingface langchain-chroma chromadb pymupdf paddleocr \
  duckduckgo-search pydantic python-jose[cryptography] passlib[bcrypt]
```

### 3. Configure Environment Variables
Create a `.env` file in the project root:
```env
OPENROUTER_API_KEY=your_openrouter_api_key
GROQ_API_KEY=your_groq_api_key
OPENWEATHERMAP_API_KEY=your_openweathermap_api_key
SCRAPER_API_KEY=your_scraperapi_key
JWT_SECRET_KEY=your_secret_key
```

### 4. Seed the Database (Optional)
```bash
python seed_db.py
```

### 5. Run the Server
```bash
uvicorn main:app --reload --host 0.0.0.0 --port 8000
```
Open `http://localhost:8000` in your browser.

---

## Running Tests
```bash
python test_optimizations.py   # FastAPI lifespan, ORJSONResponse, & BackgroundTasks concurrency
python test_agent.py           # Agentic tool routing, prompt injection, & memory tests
python test_scan_pipeline.py   # Zero-token OCR & grade extraction pipeline
```
