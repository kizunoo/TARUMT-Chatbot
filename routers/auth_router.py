"""
routers/auth_router.py
----------------------
Authentication endpoints:
  POST /auth/register  — create new student account (student_id + student_name + password)
  POST /auth/login     — get JWT token using student_id + password
  GET  /auth/me        — get current user info
  PATCH /auth/profile  — update optional profile fields
"""

import os
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from core.database.db_session import get_db
from core.database.models import (
    User, RegisterRequest, LoginRequest,
    TokenResponse, UserResponse, ProfileUpdateRequest,
)
from auth import hash_password, verify_password, create_access_token, get_current_user

router = APIRouter(prefix="/auth", tags=["Authentication"])

# The student_id that is automatically promoted to admin on registration.
# Set ADMIN_STUDENT_ID=ADMIN001 (or your actual ID) in the .env file.
ADMIN_STUDENT_ID = os.environ.get("ADMIN_STUDENT_ID", "").strip().upper()


@router.post("/register", response_model=UserResponse, status_code=status.HTTP_201_CREATED)
def register(payload: RegisterRequest, db: Session = Depends(get_db)):
    """
    Creates a new student account.
    is_admin defaults to False; automatically set True if the registered
    student_id matches ADMIN_STUDENT_ID from .env.
    """
    # Normalise student_id to uppercase for consistent lookup
    sid = payload.student_id.upper()

    if db.query(User).filter(User.student_id == sid).first():
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="A student account with this ID already exists.",
        )

    is_admin = bool(ADMIN_STUDENT_ID and sid == ADMIN_STUDENT_ID)

    user = User(
        student_id    = sid,
        student_name  = payload.student_name,
        password_hash = hash_password(payload.password),
        is_admin      = is_admin,
        birthday          = payload.birthday,
        interested_campus = payload.interested_campus,
        is_student        = payload.is_student if payload.is_student is not None else True,
        faculty_interest  = payload.faculty_interest,
        academic_level    = payload.academic_level,
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    return user


@router.post("/login", response_model=TokenResponse)
def login(payload: LoginRequest, db: Session = Depends(get_db)):
    """
    Returns a JWT access token for valid credentials.
    The JWT sub claim carries the student_id string.
    """
    sid  = payload.student_id.strip().upper()
    user = db.query(User).filter(User.student_id == sid).first()
    if not user or not verify_password(payload.password, user.password_hash):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid Student ID or password.",
        )
    token = create_access_token({"sub": user.student_id, "is_admin": user.is_admin})
    return TokenResponse(access_token=token)


@router.get("/me", response_model=UserResponse)
def me(current_user: User = Depends(get_current_user)):
    """Returns the profile of the currently authenticated student."""
    return current_user


@router.patch("/profile", response_model=UserResponse)
def update_profile(
    payload: ProfileUpdateRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """
    Allows the authenticated student to update their own optional profile fields.
    Only fields explicitly provided (non-null) in the request body are changed.
    """
    updatable = {
        "phone_number":      payload.phone_number,
        "home_address":      payload.home_address,
        "birthday":          payload.birthday,
        "interested_campus": payload.interested_campus,
        "is_student":        payload.is_student,
        "faculty_interest":  payload.faculty_interest,
        "academic_level":    payload.academic_level,
    }
    for field, value in updatable.items():
        if value is not None:
            setattr(current_user, field, value)

    db.commit()
    db.refresh(current_user)
    return current_user
