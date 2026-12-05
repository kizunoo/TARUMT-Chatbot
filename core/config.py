import os
from dotenv import load_dotenv

load_dotenv(override=True)

# ---------------------------------------------------------------------------
# Configuration Constants
# ---------------------------------------------------------------------------
_BASE_DIR           = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
KNOWLEDGE_BASE_DIR  = os.path.join(_BASE_DIR, "knowledge_base")
PERSIST_DB_DIR      = os.path.join(_BASE_DIR, "chroma_db_v2")
INGESTION_FLAG_FILE = os.path.join(PERSIST_DB_DIR, "ingestion_complete.txt")

EMBEDDING_MODEL_NAME = "sentence-transformers/all-MiniLM-L6-v2"
CHUNK_SIZE    = 800
CHUNK_OVERLAP = 120
