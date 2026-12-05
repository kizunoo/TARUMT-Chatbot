"""
migrate_db.py
-------------
One-time database migration script for the TARUMT Bot v3.0 upgrade.

What this script does:
  1. Backs up the existing database file to tarumt_bot.db.bak
  2. Drops all old tables (users, chat_sessions, chat_messages)
  3. Creates the new 3NF schema (users, courses, scholarships, enrollments, chat_history, chat_sessions, chat_messages)
  4. Seeds the Course lookup table with representative TAR UMT programmes
  5. Seeds the Scholarship lookup table with common TAR UMT scholarship tiers

Run once before starting the upgraded application:
    python migrate_db.py

Then start the server:
    uvicorn main:app --reload --host 0.0.0.0 --port 8000
"""

import os
import shutil
import json
import sqlite3

DB_FILE    = "tarumt_bot.db"
BACKUP_FILE = "tarumt_bot.db.bak"

# ---------------------------------------------------------------------------
# Step 1: Back up existing database
# ---------------------------------------------------------------------------
if os.path.exists(DB_FILE):
    shutil.copy2(DB_FILE, BACKUP_FILE)
    print(f"[Migrate] Backed up existing database to '{BACKUP_FILE}'.")
else:
    print("[Migrate] No existing database found — creating fresh.")

# ---------------------------------------------------------------------------
# Step 2: Drop old tables and create new schema via SQLAlchemy
# ---------------------------------------------------------------------------
# We import the app's own Base + engine so the schema is always in sync.
print("[Migrate] Importing models and database engine...")
from database import engine, Base, create_tables  # noqa: E402

# Removed drop_all to preserve existing database on restarts

# Import ALL new model classes so Base.metadata knows about them
from models import (  # noqa: E402, F401
    User, Course, Scholarship, Enrollment,
    ChatHistory, ChatSession, ChatMessage,
)

# Create the fresh 3NF schema
print("[Migrate] Creating new 3NF schema...")
Base.metadata.create_all(bind=engine)
print("[Migrate] Schema created successfully.")

# ---------------------------------------------------------------------------
# Step 3: Seed Course lookup table
# ---------------------------------------------------------------------------
print("[Migrate] Seeding Course lookup table...")

COURSES = [
    # FOCS — Faculty of Computing and Information Technology
    {
        "course_id":   "BSCS-KL",
        "course_name": "Bachelor of Computer Science (Honours)",
        "tuition_fee": 28500.00,
        "department":  "FOCS",
        "minimum_requirements": json.dumps({
            "Mathematics": "B",
            "English":     "C",
            "Science":     "C",
        }),
    },
    {
        "course_id":   "BSIT-KL",
        "course_name": "Bachelor of Information Technology (Honours)",
        "tuition_fee": 27000.00,
        "department":  "FOCS",
        "minimum_requirements": json.dumps({
            "Mathematics": "C",
            "English":     "C",
        }),
    },
    {
        "course_id":   "BSSE-KL",
        "course_name": "Bachelor of Software Engineering (Honours)",
        "tuition_fee": 29000.00,
        "department":  "FOCS",
        "minimum_requirements": json.dumps({
            "Mathematics": "B",
            "English":     "C",
            "Physics":     "C",
        }),
    },
    {
        "course_id":   "DCS-KL",
        "course_name": "Diploma in Computer Science",
        "tuition_fee": 12500.00,
        "department":  "FOCS",
        "minimum_requirements": json.dumps({
            "Mathematics": "C",
            "English":     "D",
        }),
    },
    # FAFB — Faculty of Accountancy, Finance and Business
    {
        "course_id":   "BACC-KL",
        "course_name": "Bachelor of Accountancy (Honours)",
        "tuition_fee": 26000.00,
        "department":  "FAFB",
        "minimum_requirements": json.dumps({
            "Mathematics":  "B",
            "English":      "C",
            "Accounting":   "C",
        }),
    },
    {
        "course_id":   "BBIZ-KL",
        "course_name": "Bachelor of Business Administration (Honours)",
        "tuition_fee": 25000.00,
        "department":  "FAFB",
        "minimum_requirements": json.dumps({
            "English":      "C",
            "Mathematics":  "C",
        }),
    },
    # FOET — Faculty of Engineering and Technology
    {
        "course_id":   "BCE-KL",
        "course_name": "Bachelor of Civil Engineering (Honours)",
        "tuition_fee": 32000.00,
        "department":  "FOET",
        "minimum_requirements": json.dumps({
            "Mathematics": "B",
            "Physics":     "B",
            "Chemistry":   "C",
            "English":     "C",
        }),
    },
    {
        "course_id":   "BEE-KL",
        "course_name": "Bachelor of Electrical Engineering (Honours)",
        "tuition_fee": 33000.00,
        "department":  "FOET",
        "minimum_requirements": json.dumps({
            "Mathematics": "B",
            "Physics":     "B",
            "English":     "C",
        }),
    },
    # FCCI — Faculty of Communication and Creative Industries
    {
        "course_id":   "BMC-KL",
        "course_name": "Bachelor of Mass Communication (Honours)",
        "tuition_fee": 24000.00,
        "department":  "FCCI",
        "minimum_requirements": json.dumps({
            "English":  "B",
            "Bahasa Malaysia": "C",
        }),
    },
    # FSSH — Faculty of Social Science and Humanities
    {
        "course_id":   "BHOS-KL",
        "course_name": "Bachelor of Science in Hospitality Management (Honours)",
        "tuition_fee": 23000.00,
        "department":  "FSSH",
        "minimum_requirements": json.dumps({
            "English":  "C",
            "Bahasa Malaysia": "C",
        }),
    },
    # FASC — Faculty of Applied Sciences
    {
        "course_id":   "BSAC-KL",
        "course_name": "Bachelor of Science (Honours) in Analytical Chemistry",
        "tuition_fee": 25500.00,
        "department":  "FASC",
        "minimum_requirements": json.dumps({
            "Chemistry": "C",
            "Mathematics": "C",
            "English": "C",
        }),
    },
    {
        "course_id":   "BSSC-KL",
        "course_name": "Bachelor of Science (Honours) in Sports and Exercise Science",
        "tuition_fee": 24000.00,
        "department":  "FASC",
        "minimum_requirements": json.dumps({
            "Biology": "C",
            "Mathematics": "C",
            "English": "C",
        }),
    },
    # Additional FCCI courses
    {
        "course_id":   "BDGD-KL",
        "course_name": "Bachelor of Design (Honours) in Graphic Design",
        "tuition_fee": 26500.00,
        "department":  "FCCI",
        "minimum_requirements": json.dumps({
            "Art": "C",
            "English": "C",
        }),
    },
    # Foundation
    {
        "course_id":   "FOS-KL",
        "course_name": "Foundation in Science",
        "tuition_fee": 9500.00,
        "department":  "FOCS/FOET",
        "minimum_requirements": json.dumps({
            "Mathematics": "C",
            "Science":     "C",
            "English":     "C",
        }),
    },
    {
        "course_id":   "FOA-KL",
        "course_name": "Foundation in Arts",
        "tuition_fee": 9000.00,
        "department":  "FAFB/FCCI/FSSH",
        "minimum_requirements": json.dumps({
            "English":         "C",
            "Bahasa Malaysia": "C",
        }),
    },
]

conn   = sqlite3.connect(DB_FILE)
cursor = conn.cursor()

for c in COURSES:
    cursor.execute(
        """INSERT OR REPLACE INTO courses
           (course_id, course_name, tuition_fee, department, minimum_requirements)
           VALUES (?, ?, ?, ?, ?)""",
        (c["course_id"], c["course_name"], c["tuition_fee"], c["department"], c["minimum_requirements"]),
    )
print(f"[Migrate] Inserted {len(COURSES)} courses.")

# ---------------------------------------------------------------------------
# Step 4: Seed Scholarship lookup table
# ---------------------------------------------------------------------------
print("[Migrate] Seeding Scholarship lookup table...")

SCHOLARSHIPS = [
    {
        "name":            "TAR UMT Excellence Scholarship (Full — 9A+)",
        "criteria":        json.dumps({"min_As": 9}),
        "coverage_amount": 100.0,   # 100% tuition waiver
    },
    {
        "name":            "TAR UMT Merit Scholarship (Partial — 7A to 8A)",
        "criteria":        json.dumps({"min_As": 7}),
        "coverage_amount": 50.0,    # 50% tuition waiver
    },
    {
        "name":            "TAR UMT Bursary Award (5A to 6A)",
        "criteria":        json.dumps({"min_As": 5}),
        "coverage_amount": 25.0,    # 25% tuition waiver
    },
    {
        "name":            "SPM Distinction Award (3A to 4A)",
        "criteria":        json.dumps({"min_As": 3}),
        "coverage_amount": 10.0,    # 10% tuition waiver
    },
]

for s in SCHOLARSHIPS:
    cursor.execute(
        """INSERT INTO scholarships (name, criteria, coverage_amount)
           VALUES (?, ?, ?)""",
        (s["name"], s["criteria"], s["coverage_amount"]),
    )
print(f"[Migrate] Inserted {len(SCHOLARSHIPS)} scholarships.")

conn.commit()
conn.close()

# ---------------------------------------------------------------------------
# Done
# ---------------------------------------------------------------------------
print()
print("=" * 60)
print("[Migrate] Migration complete!")
print(f"[Migrate] New database: '{DB_FILE}'")
print(f"[Migrate] Backup:       '{BACKUP_FILE}'")
print()
print("Next steps:")
print("  1. Add ADMIN_STUDENT_ID=<your_id> to your .env file")
print("  2. Add OPENWEATHERMAP_API_KEY=<your_key> to your .env file")
print("  3. Run: uvicorn main:app --reload --host 0.0.0.0 --port 8000")
print("=" * 60)
