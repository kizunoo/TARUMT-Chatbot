import json
import random
from datetime import datetime

FIRST_NAMES = ['Wei Jie', 'Xin Yi', 'Jun Hao', 'Hui Ling', 'Kai Xiang', 'Li Ying', 'Zhi Wei', 'Mei Ling', 'Jia Hui', 'Yong Kang', 'Shu Wen', 'Cheng Han', 'Jing Yi', 'Boon Kiat', 'Pei Xuan', 'Kok Weng', 'Shi Min', 'Yi Xuan', 'Zi Yang', 'Ee Von', 'Amirul', 'Nurul Ain', 'Hafiz', 'Siti Aisyah', 'Izzat', 'Farah', 'Haziq', 'Nur Hidayah', 'Danial', 'Aina', 'Azfar', 'Nabilah', 'Ridhwan', 'Hanis', 'Zikri', 'Anis', 'Farhan', 'Syafiqah', 'Irfan', 'Farhana', 'Dinesh', 'Priya', 'Arjun', 'Kavitha', 'Rajan', 'Nithya', 'Suresh', 'Lavanya', 'Vikram', 'Anitha']
LAST_NAMES_CH = ['Tan', 'Lim', 'Wong', 'Lee', 'Ng', 'Chan', 'Ong', 'Yap', 'Goh', 'Cheah']
LAST_NAMES_MY = ['bin Abdullah', 'binti Ahmad', 'bin Hassan', 'binti Razak', 'bin Ismail', 'binti Yusof', 'bin Rahman', 'binti Ali']
LAST_NAMES_IN = ['Krishnan', 'Pillai', 'Raju', 'Nair', 'Subramaniam']

def random_name():
    first = random.choice(FIRST_NAMES)
    if first in FIRST_NAMES[20:40]: last = random.choice(LAST_NAMES_MY)
    elif first in FIRST_NAMES[40:]: last = random.choice(LAST_NAMES_IN)
    else: last = random.choice(LAST_NAMES_CH)
    return f"{first} {last}"

FACULTY_DATA = {
    "Faculty of Computing and Information Technology": {"subjects": [["Introduction to Programming", "Database Management", "Discrete Mathematics", "Systems Analysis"], ["Data Structures & Algorithms", "Object-Oriented Programming", "Web Development", "Operating Systems"], ["Cloud Computing", "Artificial Intelligence Foundations", "Software Engineering Project", "Cybersecurity Essentials"]], "fee_base": 5200.0},
    "Faculty of Social Science and Humanities": {"subjects": [["Culinary Essentials", "Food Safety & Sanitation", "Introduction to Hospitality", "Basic Baking"], ["Gastronomy", "Kitchen Management", "Menu Design & Cost Control", "Quantity Food Production"], ["Advanced Culinary Artistry", "Food & Beverage Law", "Catering Operations", "Gastropreneurship"]], "fee_base": 6100.0},
    "Faculty of Engineering and Technology": {"subjects": [["Engineering Mathematics 1", "Circuit Analysis", "Programming for Engineers", "Digital Electronics"], ["Microcontrollers & Embedded Systems", "Robotics Kinematics", "Signals and Systems", "Control Systems"], ["Automation System Design", "Machine Vision", "Engineering Project Management", "Mechatronics Capstone"]], "fee_base": 5800.0},
    "Faculty of Accountancy, Finance and Business": {"subjects": [["Principles of Accounting", "Business Mathematics", "Microeconomics", "Business Communication"], ["Financial Accounting", "Management Accounting", "Business Law", "Marketing Principles"], ["Advanced Financial Reporting", "Auditing", "Corporate Finance", "Strategic Management"]], "fee_base": 5000.0}
}
SEM_FEE_MULTIPLIER = {1: 1.0, 2: 1.0, 3: 0.5}
STREETS = ["Jalan Genting Kelang", "Jalan Gombak", "Jalan Pahang", "Setapak Jaya", "Wangsa Maju", "Jalan Ipoh", "Jalan Ampang", "Jalan Kepong", "Taman Melati", "Sri Rampai"]
CAMPUSES = ["Kuala Lumpur", "Perak", "Johor", "Pahang", "Sabah"]

students = []
faculties = list(FACULTY_DATA.keys())
used_names = set()
for i in range(1, 51):
    full_name = random_name()
    while full_name in used_names: full_name = random_name()
    used_names.add(full_name)
    student_id = f"23WMR{str(i).zfill(5)}"
    fac = random.choice(faculties)
    fac_data = FACULTY_DATA[fac]
    year = random.randint(1, 3)
    sem = random.randint(1, 3)
    campus = random.choice(CAMPUSES)
    subjects_list = fac_data["subjects"][year - 1]
    base_fee = fac_data["fee_base"] + random.uniform(-200, 400)
    sem_fee = round(base_fee * SEM_FEE_MULTIPLIER[sem], 2)
    outstanding = random.choice([True, False, False, False])
    history = []
    base_yr = 2024
    sem_months = {1: 1, 2: 6, 3: 10}
    for y in range(1, year + 1):
        sems_in_year = range(1, sem + 1) if y == year else range(1, 4)
        for s in sems_in_year:
            pay_month = sem_months.get(s, 1)
            pay_year = base_yr + y
            paid_date = datetime(pay_year, pay_month, random.randint(5, 20))
            is_current = (y == year and s == sem)
            fee_amt = round((base_fee * SEM_FEE_MULTIPLIER[s]) + random.uniform(-50, 50), 2)
            short_str = "(Short)" if s == 3 else ""
            history.append({"semester": f"Y{y}S{s}{short_str}", "amount": fee_amt, "status": "Outstanding" if (is_current and outstanding) else "Paid", "date": paid_date.strftime("%Y-%m-%d")})
    bday = datetime(random.randint(2001, 2005), random.randint(1, 12), random.randint(1, 28))
    
    # Adding subjects with predefined grades for realism
    grades = ["A", "B", "C", "A+", "B+"]
    completed_courses = [{"subject": sub, "grade": random.choice(grades)} for sub in subjects_list]

    student = {
        "student_id": student_id,
        "student_name": full_name,
        "phone_number": f"01{random.randint(0,9)}-{random.randint(1000000, 9999999)}",
        "home_address": f"{random.randint(1, 100)}, {random.choice(STREETS)}, Kuala Lumpur",
        "birthday": bday.strftime("%Y-%m-%d"),
        "is_student": True,
        "interested_campus": campus,
        "faculty_interest": fac,
        "academic_level": "Bachelor's Degree",
        "academic_year": year,
        "current_semester": sem,
        "semester_fees": sem_fee,
        "fees_outstanding": outstanding,
        "fees_history": history,
        "current_subjects": subjects_list,
        "completed_courses": completed_courses
    }
    students.append(student)

with open("students_source.json", "w") as f:
    json.dump(students, f, indent=4)
print("Generated students_source.json successfully.")
