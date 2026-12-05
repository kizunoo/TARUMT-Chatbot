"""
seed_db.py
----------
Drops and re-populates the database with:
  - 1 admin account
  - 50 student accounts with realistic TAR UMT academic/financial data

TAR UMT Semester Structure:
  Semester 1: ~4 months (long)
  Semester 2: ~4 months (long)
  Semester 3: ~2 months (short / elective)
"""

import json
from datetime import datetime
from core.database.db_session import SessionLocal, create_tables
from core.database.models import User
from auth import hash_password

# ---------------------------------------------------------------------------
# Faculty data: subjects per year and base semester fees
# TAR UMT has 3 semesters: Sem1 (4mo), Sem2 (4mo), Sem3 short (2mo)
# ---------------------------------------------------------------------------
FACULTY_DATA = {
    "Faculty of Computing and Information Technology": {
        "subjects": [
            ["Introduction to Programming", "Database Management", "Discrete Mathematics", "Systems Analysis"],
            ["Data Structures & Algorithms", "Object-Oriented Programming", "Web Development", "Operating Systems"],
            ["Cloud Computing", "Artificial Intelligence Foundations", "Software Engineering Project", "Cybersecurity Essentials"],
        ],
        "fee_base": 5200.0,
    },
    "Faculty of Social Science and Humanities": {
        "subjects": [
            ["Culinary Essentials", "Food Safety & Sanitation", "Introduction to Hospitality", "Basic Baking"],
            ["Gastronomy", "Kitchen Management", "Menu Design & Cost Control", "Quantity Food Production"],
            ["Advanced Culinary Artistry", "Food & Beverage Law", "Catering Operations", "Gastropreneurship"],
        ],
        "fee_base": 6100.0,
    },
    "Faculty of Engineering and Technology": {
        "subjects": [
            ["Engineering Mathematics 1", "Circuit Analysis", "Programming for Engineers", "Digital Electronics"],
            ["Microcontrollers & Embedded Systems", "Robotics Kinematics", "Signals and Systems", "Control Systems"],
            ["Automation System Design", "Machine Vision", "Engineering Project Management", "Mechatronics Capstone"],
        ],
        "fee_base": 5800.0,
    },
    "Faculty of Accountancy, Finance and Business": {
        "subjects": [
            ["Principles of Accounting", "Business Mathematics", "Microeconomics", "Business Communication"],
            ["Financial Accounting", "Management Accounting", "Business Law", "Marketing Principles"],
            ["Advanced Financial Reporting", "Auditing", "Corporate Finance", "Strategic Management"],
        ],
        "fee_base": 5000.0,
    },
    "Faculty of Communication and Creative Industries": {
        "subjects": [
            ["Introduction to Mass Communication", "Media Writing", "Visual Communication", "Digital Literacy"],
            ["Broadcast Journalism", "Public Relations", "Media Ethics", "Multimedia Production"],
            ["Digital Marketing Strategy", "Film Production", "Brand Management", "Communication Research"],
        ],
        "fee_base": 4900.0,
    },
}

# Semester fee multiplier: Sem3 (short) costs about half
SEM_FEE_MULTIPLIER = {1: 1.0, 2: 1.0, 3: 0.5}

STREETS = [
    "Jalan Genting Kelang", "Jalan Gombak", "Jalan Pahang",
    "Setapak Jaya", "Wangsa Maju", "Jalan Ipoh", "Jalan Ampang",
    "Jalan Kepong", "Taman Melati", "Sri Rampai",
]

CAMPUSES = ["Kuala Lumpur", "Perak", "Johor", "Pahang", "Sabah"]


def seed_academic_users():
    create_tables()
    db = SessionLocal()
    try:
        # Check if database is already seeded
        if db.query(User).first():
            print("Database is already seeded. Skipping.")
            return

        # ------------------------------------------------------------------
        # 1. Admin account
        # ------------------------------------------------------------------
        admin = User(
            student_id="ADMIN",
            student_name="Admin Office",
            password_hash=hash_password("admin123"),
            is_admin=True,
            phone_number="03-41450000",
            home_address="TAR UMT Main Campus, Jalan Genting Kelang, Kuala Lumpur",
            is_student=False,
            academic_year=0,
            current_semester=0,
            semester_fees=0.0,
            fees_outstanding=False,
        )
        db.add(admin)

        # ------------------------------------------------------------------
        # 2. 50 students from static JSON
        # ------------------------------------------------------------------
        with open("students_source.json", "r", encoding="utf-8") as f:
            students_data = json.load(f)

        for s_data in students_data:
            student = User(
                student_id=s_data["student_id"],
                student_name=s_data["student_name"],
                password_hash=hash_password("password123"),
                is_admin=False,
                phone_number=s_data["phone_number"],
                home_address=s_data["home_address"],
                birthday=s_data["birthday"],
                is_student=s_data["is_student"],
                interested_campus=s_data["interested_campus"],
                faculty_interest=s_data["faculty_interest"],
                academic_level=s_data["academic_level"],
                academic_year=s_data["academic_year"],
                current_semester=s_data["current_semester"],
                semester_fees=s_data["semester_fees"],
                fees_outstanding=s_data["fees_outstanding"],
                fees_history=json.dumps(s_data["fees_history"]),
                current_subjects=json.dumps(s_data["current_subjects"]),
            )
            db.add(student)

        db.commit()
        print("Database seeded: 1 admin + 50 students from static JSON source.")
        print("Admin login: ADMIN / admin123")
        print("Student login: 23WMR00001 to 23WMR00050 / password123")

    except Exception as e:
        db.rollback()
        print(f"Seeding failed: {e}")
        raise
    finally:
        db.close()


if __name__ == "__main__":
    seed_academic_users()
