"""
models.py
---------
SQLAlchemy ORM models (3NF) and Pydantic v2 schemas for the TARUMT Bot.

DDL Tables (3rd Normal Form):
  - users        : Student accounts keyed by student_id (e.g. 23WMR09943)
  - courses      : Lookup table of all degree programmes
  - scholarships : Lookup table of financial aid tiers
  - enrollments  : Transitional table linking students to courses + grades
  - chat_history : Flat, chronological per-student message log
  - chat_sessions: Logical grouping of chat_history rows (retained for multi-session UI)
"""

import json
from datetime import datetime
from typing import Optional, List

from sqlalchemy import (
    Column, Integer, String, Text, DateTime,
    ForeignKey, Boolean, Float
)
from sqlalchemy.orm import relationship
from pydantic import BaseModel, field_validator

from core.database.db_session import Base


# ===========================================================================
# SQLAlchemy ORM Models
# ===========================================================================

class User(Base):
    """
    Primary student account table.
    PK: student_id — the TAR UMT matrix number (e.g. '23WMR09943').
    """
    __tablename__ = "users"

    student_id    = Column(String(20),  primary_key=True, index=True, nullable=False)
    student_name  = Column(String(128), nullable=False, default="")
    password_hash = Column(String(256), nullable=False)
    is_admin      = Column(Boolean,     default=False,   nullable=False)
    created_at    = Column(DateTime,    default=datetime.utcnow, nullable=False)

    # Extended profile fields (optional, set via /auth/profile PATCH)
    birthday          = Column(String(32),  nullable=True)
    interested_campus = Column(String(64),  nullable=True)
    is_student        = Column(Boolean,     default=True,  nullable=False)
    faculty_interest  = Column(String(64),  nullable=True)
    academic_level    = Column(String(64),  nullable=True)
    phone_number      = Column(String(20),  nullable=False, default="000-0000000")
    home_address      = Column(Text,        nullable=True)

    # Academic & Financial Records (denormalized for quick agent lookup)
    academic_year    = Column(Integer, default=1,   nullable=False)
    current_semester = Column(Integer, default=1,   nullable=False)
    semester_fees    = Column(Float,   default=0.0, nullable=False)
    fees_outstanding = Column(Boolean, default=False, nullable=False)
    fees_history     = Column(Text,    nullable=True)  # JSON string
    current_subjects = Column(Text,    nullable=True)  # JSON string

    # Relationships
    enrollments          = relationship("Enrollment",         back_populates="student",      cascade="all, delete-orphan")
    chat_history         = relationship("ChatHistory",        back_populates="student",      cascade="all, delete-orphan",
                                        order_by="ChatHistory.timestamp")
    sessions             = relationship("ChatSession",        back_populates="owner",        cascade="all, delete-orphan")
    event_rsvps          = relationship("EventRSVP",          back_populates="student",      cascade="all, delete-orphan")
    student_scholarships = relationship("StudentScholarship", back_populates="student",      cascade="all, delete-orphan")


class Program(Base):
    """
    Lookup table for all TAR UMT degree programmes.
    minimum_requirements stores a JSON object mapping subjects to minimum grades
    e.g. {"Mathematics": "B", "Physics": "C"}.
    """
    __tablename__ = "programs"

    program_code         = Column(String(32),  primary_key=True, index=True, nullable=False)
    program_name         = Column(String(256), nullable=False)
    tuition_fee          = Column(Float,       nullable=False, default=0.0)
    department           = Column(String(128), nullable=False, default="")
    minimum_requirements = Column(Text,        nullable=True)   # JSON string

    enrollments = relationship("Enrollment", back_populates="program")


class Scholarship(Base):
    """
    Lookup table for financial aid tiers.
    criteria stores a JSON object mapping exam type to required grades
    e.g. {"SPM": {"min_As": 9}, "A_Level": {"min_grade": "A"}}.
    """
    __tablename__ = "scholarships"

    scholarship_id  = Column(Integer,     primary_key=True, autoincrement=True)
    name            = Column(String(128), nullable=False)
    criteria        = Column(Text,        nullable=True)   # JSON string
    coverage_amount = Column(Float,       nullable=False, default=0.0)

    student_scholarships = relationship("StudentScholarship", back_populates="scholarship", cascade="all, delete-orphan")


class Enrollment(Base):
    """
    Junction table: maps a student to a full degree Program they are enrolled in.
    cgpa reflects their overall grade for that programme.
    Satisfies 3NF — no transitive dependencies.
    """
    __tablename__ = "enrollments"

    enrollment_id = Column(Integer,    primary_key=True, autoincrement=True)
    student_id    = Column(String(20), ForeignKey("users.student_id"),       nullable=False)
    program_code  = Column(String(32), ForeignKey("programs.program_code"),  nullable=False)
    cgpa          = Column(Float,      nullable=True)    # Overall CGPA for this programme
    status        = Column(String(32), nullable=False,   default="Active")   # Active | Graduated | Dropped
    intake_batch  = Column(String(32), nullable=True)    # e.g. "May 2026"

    student = relationship("User",    back_populates="enrollments")
    program = relationship("Program", back_populates="enrollments")


class ChatHistory(Base):
    """
    Flat, chronological message log keyed by student_id.
    Each row is a single sent/received message — no sessions required.
    """
    __tablename__ = "chat_history"

    id          = Column(Integer,     primary_key=True, autoincrement=True)
    student_id  = Column(String(20),  ForeignKey("users.student_id"), nullable=False)
    sender_role = Column(String(16),  nullable=False)   # 'user' | 'assistant'
    message     = Column(Text,        nullable=False)
    timestamp   = Column(DateTime,    default=datetime.utcnow, nullable=False)

    student = relationship("User", back_populates="chat_history")


class ChatSession(Base):
    """
    Optional logical grouping for the sidebar.
    Re-keyed to student_id (String FK) instead of the old Integer user.id.
    """
    __tablename__ = "chat_sessions"

    id         = Column(Integer,    primary_key=True, autoincrement=True)
    student_id = Column(String(20), ForeignKey("users.student_id"), nullable=False)
    title      = Column(String(120), nullable=False, default="New Chat")
    created_at = Column(DateTime,   default=datetime.utcnow, nullable=False)

    owner    = relationship("User", back_populates="sessions")
    messages = relationship("ChatMessage", back_populates="session",
                            cascade="all, delete-orphan",
                            order_by="ChatMessage.created_at")


class ChatMessage(Base):
    """
    Individual messages inside a ChatSession (for session-scoped history view).
    """
    __tablename__ = "chat_messages"

    id         = Column(Integer,    primary_key=True, autoincrement=True)
    session_id = Column(Integer,    ForeignKey("chat_sessions.id"), nullable=False)
    role       = Column(String(16), nullable=False)   # 'user' | 'assistant'
    content    = Column(Text,       nullable=False)
    sources    = Column(Text,       default="[]")     # JSON-encoded list[str]
    created_at = Column(DateTime,   default=datetime.utcnow, nullable=False)

    session = relationship("ChatSession", back_populates="messages")

    @property
    def sources_list(self) -> List[str]:
        try:
            return json.loads(self.sources or "[]")
        except Exception:
            return []


class CampusEvent(Base):
    """
    Asynchronous social media post cache — populated by sync_socials.py.
    Stores scraped/imported Instagram & Facebook posts from official TAR UMT
    accounts so the AI agent can answer questions about live campus events
    without hitting Meta's login wall at query-time.

    3NF compliance:
      - PK: event_id (surrogate)
      - No transitive dependencies — all non-key columns depend solely on event_id
      - source + post_url together form a natural unique key (enforced via unique=True)
    """
    __tablename__ = "campus_events"

    event_id           = Column(Integer,     primary_key=True, autoincrement=True)
    source             = Column(String(128),  nullable=False, index=True)
                                              # e.g. 'instagram_tarumt.official'
    post_text          = Column(Text,         nullable=True)
    date_posted        = Column(DateTime,     nullable=True, index=True)
    extracted_keywords = Column(Text,         nullable=True)   # comma-separated
    post_url           = Column(String(512),  nullable=True, unique=True)
    raw_json           = Column(Text,         nullable=True)   # full API payload
    synced_at          = Column(DateTime,     default=datetime.utcnow, nullable=False)

    rsvps = relationship("EventRSVP", back_populates="event", cascade="all, delete-orphan")


class EventRSVP(Base):
    """
    Junction table anchoring campus_events to users.
    Tracks whether a student has RSVP'd to a campus event.
    """
    __tablename__ = "event_rsvps"

    id         = Column(Integer,    primary_key=True, autoincrement=True)
    student_id = Column(String(20), ForeignKey("users.student_id"),         nullable=False)
    event_id   = Column(Integer,    ForeignKey("campus_events.event_id"),    nullable=False)
    status     = Column(String(32), nullable=False, default="attending")

    student = relationship("User",         back_populates="event_rsvps")
    event   = relationship("CampusEvent",  back_populates="rsvps")


class StudentScholarship(Base):
    """
    Junction table anchoring scholarships to users.
    Tracks a student's scholarship application and its current status.
    """
    __tablename__ = "student_scholarships"

    id                 = Column(Integer,    primary_key=True, autoincrement=True)
    student_id         = Column(String(20), ForeignKey("users.student_id"),           nullable=False)
    scholarship_id     = Column(Integer,    ForeignKey("scholarships.scholarship_id"), nullable=False)
    application_status = Column(String(32), nullable=False, default="pending")

    student     = relationship("User",        back_populates="student_scholarships")
    scholarship = relationship("Scholarship", back_populates="student_scholarships")



# ===========================================================================
# Pydantic Schemas
# ===========================================================================

# --- Auth ---

class RegisterRequest(BaseModel):
    student_id:   str
    student_name: str
    password:     str

    # Optional extended profile
    birthday:          Optional[str]  = None
    interested_campus: Optional[str]  = None
    is_student:        Optional[bool] = True
    faculty_interest:  Optional[str]  = None
    academic_level:    Optional[str]  = None

    @field_validator("student_id")
    @classmethod
    def validate_student_id(cls, v: str) -> str:
        v = v.strip().upper()
        if len(v) < 5:
            raise ValueError("Student ID must be at least 5 characters (e.g. 23WMR09943).")
        if len(v) > 20:
            raise ValueError("Student ID must be at most 20 characters.")
        return v

    @field_validator("student_name")
    @classmethod
    def validate_name(cls, v: str) -> str:
        v = v.strip()
        if len(v) < 2:
            raise ValueError("Full name must be at least 2 characters.")
        return v

    @field_validator("password")
    @classmethod
    def password_length(cls, v: str) -> str:
        if len(v) < 6:
            raise ValueError("Password must be at least 6 characters.")
        return v


class LoginRequest(BaseModel):
    student_id: str
    password:   str


class TokenResponse(BaseModel):
    access_token: str
    token_type:   str = "bearer"


class UserResponse(BaseModel):
    student_id:   str
    student_name: str
    is_admin:     bool
    created_at:   datetime

    # Extended profile
    birthday:          Optional[str]  = None
    interested_campus: Optional[str]  = None
    is_student:        bool           = True
    faculty_interest:  Optional[str]  = None
    academic_level:    Optional[str]  = None
    phone_number:      str            = "000-0000000"
    home_address:      Optional[str]  = None

    # Academic & Financial
    academic_year:    int   = 1
    current_semester: int   = 1
    semester_fees:    float = 0.0
    fees_outstanding: bool  = False
    fees_history:     Optional[str] = None
    current_subjects: Optional[str] = None

    model_config = {"from_attributes": True}


class ProfileUpdateRequest(BaseModel):
    """Fields the authenticated user may update on their own profile."""
    phone_number:      Optional[str]  = None
    home_address:      Optional[str]  = None
    birthday:          Optional[str]  = None
    interested_campus: Optional[str]  = None
    is_student:        Optional[bool] = None
    faculty_interest:  Optional[str]  = None
    academic_level:    Optional[str]  = None


# --- Chat ---

class HistoryMessage(BaseModel):
    role:    str  # 'user' | 'assistant'
    content: str


class ChatRequest(BaseModel):
    question:    str
    session_id:  Optional[int]              = None
    history:     Optional[List[HistoryMessage]] = None   # guest (no-token) history
    avatar_mode: bool                       = False
    # Optional: grades context from a previously uploaded transcript
    attached_context: Optional[str]         = None


class ChatResponse(BaseModel):
    answer:     str
    sources:    List[str]
    session_id: Optional[int] = None
    message_id: Optional[int] = None


# --- Chat History ---

class ChatHistoryItem(BaseModel):
    id:          int
    sender_role: str
    message:     str
    timestamp:   datetime

    model_config = {"from_attributes": True}


# --- Upload ---

class UploadResponse(BaseModel):
    extracted_grades: str    # Structured text describing subjects + grades found
    summary_message:  str    # Human-readable confirmation to show in the chat UI


# --- Sessions ---

class SessionResponse(BaseModel):
    id:         int
    title:      str
    created_at: datetime

    model_config = {"from_attributes": True}


class MessageResponse(BaseModel):
    id:         int
    role:       str
    content:    str
    sources:    List[str]
    created_at: datetime

    model_config = {"from_attributes": True}

    @classmethod
    def from_orm_message(cls, msg: "ChatMessage") -> "MessageResponse":
        return cls(
            id=msg.id,
            role=msg.role,
            content=msg.content,
            sources=msg.sources_list,
            created_at=msg.created_at,
        )


# --- Admin ---

class AdminUserResponse(BaseModel):
    student_id:    str
    student_name:  str
    is_admin:      bool
    created_at:    datetime
    message_count: int = 0

    model_config = {"from_attributes": True}


class SystemStats(BaseModel):
    total_users:    int
    total_messages: int
    indexed_chunks: int
    reindex_status: str


class ConversationMessage(BaseModel):
    role:      str       # 'user' | 'assistant'
    content:   str
    timestamp: datetime

    model_config = {"from_attributes": True}


class UserConversation(BaseModel):
    student_id:   str
    student_name: str
    messages:     List[ConversationMessage]


class AnalyzeRequest(BaseModel):
    prompt: str   # e.g. "Give me the top 6 most commonly asked questions"


class AnalyzeResponse(BaseModel):
    result: str   # The AI-generated analysis
