import json
import logging
from langchain_core.tools import tool

logger = logging.getLogger("student_tools")

@tool
def get_student_records(student_id: str) -> str:
    """
    Fetches the academic and financial records for the specified student from the database.

    Args:
        student_id: The TAR UMT matrix number (e.g., '23WMR09943').
    """
    try:
        from core.database.db_session import SessionLocal
        from core.database.models import User, Enrollment

        db = SessionLocal()
        try:
            user = db.query(User).filter(User.student_id == student_id.upper()).first()
            if not user:
                return f"No student record found for ID '{student_id}'."

            try:
                subjects = json.loads(user.current_subjects or "[]") if user.current_subjects else []
                subjects_str = ", ".join(subjects) if subjects else "Not enrolled"
            except Exception:
                subjects_str = user.current_subjects or "Not enrolled"

            try:
                history  = json.loads(user.fees_history or "[]") if user.fees_history else []
                hist_str = " | ".join(
                    f"{h.get('semester','?')}: RM{h.get('amount',0):.0f} ({h.get('status','?')})"
                    for h in history
                ) or "No payment history"
            except Exception:
                hist_str = "No payment history"

            enrollments = db.query(Enrollment).filter(Enrollment.student_id == user.student_id).all()
            enroll_str  = ", ".join(
                f"{e.program_code} (CGPA: {e.cgpa or 'N/A'}) [{e.status}]" for e in enrollments
            ) or "No formal enrollments"

            return (
                f"STUDENT RECORD — {user.student_name} ({user.student_id})\n"
                f"Academic Year: {user.academic_year} | Semester: {user.current_semester}\n"
                f"Semester Fees: RM{user.semester_fees:.2f}\n"
                f"Outstanding: {'YES — Payment Overdue' if user.fees_outstanding else 'NO — Fully Paid'}\n"
                f"Current Subjects: {subjects_str}\n"
                f"Enrollments: {enroll_str}\n"
                f"Payment History: {hist_str}\n"
                f"Campus: {user.interested_campus or 'N/A'} | Faculty: {user.faculty_interest or 'N/A'}"
            )
        finally:
            db.close()
    except Exception as e:
        logger.error("get_student_records error: %s", e)
        return "Unable to retrieve student records due to a system error."
