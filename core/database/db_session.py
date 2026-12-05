"""
database.py
-----------
SQLAlchemy engine + session factory for the TARUMT Bot web app.
Uses SQLite stored at ./tarumt_bot.db (relative to working directory).
"""

from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker, declarative_base

SQLALCHEMY_DATABASE_URL = "sqlite:///./tarumt_bot.db"

engine = create_engine(
    SQLALCHEMY_DATABASE_URL,
    connect_args={"check_same_thread": False},  # Required for SQLite + threading
)

@event.listens_for(engine, "connect")
def set_sqlite_pragma(dbapi_connection, connection_record):
    cursor = dbapi_connection.cursor()
    cursor.execute("PRAGMA journal_mode=WAL")
    cursor.execute("PRAGMA synchronous=NORMAL")
    cursor.execute("PRAGMA cache_size=-64000")
    cursor.execute("PRAGMA foreign_keys=ON")
    cursor.close()

SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)

Base = declarative_base()


def get_db():
    """FastAPI dependency: yields a SQLAlchemy session and closes it afterwards."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def create_tables():
    """Creates all ORM tables in the database. Called once on startup."""
    # Import all models so SQLAlchemy metadata is populated before create_all.
    from core.database.models import (  # noqa: F401
        User, Program, Scholarship, Enrollment,
        ChatHistory, ChatSession, ChatMessage,
        CampusEvent, EventRSVP, StudentScholarship,
    )
    Base.metadata.create_all(bind=engine)
