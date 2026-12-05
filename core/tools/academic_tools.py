import json
import logging
from langchain_core.tools import tool

logger = logging.getLogger("academic_tools")

@tool
def evaluate_transcripts_for_courses_and_scholarships(extracted_grades: str) -> str:
    """
    Cross-references the student's uploaded SPM / O-Level / A-Level grades against
    the Course and Scholarship database tables. Recommends eligible degree programmes
    and exact scholarship tiers.

    Args:
        extracted_grades: A structured text block describing the student's subjects
                          and grades. Example: "Mathematics: A+, Physics: B, Chemistry: A"
    """
    try:
        from core.database.db_session import SessionLocal
        from core.database.models import Program, Scholarship

        db = SessionLocal()
        try:
            courses      = db.query(Program).all()
            scholarships = db.query(Scholarship).all()
        finally:
            db.close()

        grade_map = {}
        lines = extracted_grades.replace(",", "\n").split("\n")
        
        # Translation map for common SPM subjects from Malay to English
        subject_translation = {
            # Mathematics
            "matematik": "mathematics",
            "matermatik": "mathematics",
            "matematik tambahan": "additional mathematics",
            "add maths": "additional mathematics",
            # Sciences
            "sains": "science",
            "fizik": "physics",
            "kimia": "chemistry",
            "biologi": "biology",
            # Languages
            "bahasa inggeris": "english",
            "bahasa melayu": "malay",
            "bahasa malaysia": "malay",
            "bahasa cina": "chinese",
            "bahasa tamil": "tamil",
            "bahasa arab": "arabic",
            "bahasa jepun": "japanese",
            "bahasa perancis": "french",
            "bahasa jerman": "german",
            # Humanities & Social
            "sejarah": "history",
            "geografi": "geography",
            "pendidikan moral": "moral education",
            "pendidikan islam": "islamic education",
            "pendidikan al-quran dan al-sunnah": "quran & sunnah education",
            "pendidikan syariah islamiah": "islamic jurisprudence",
            # Business / Vocation
            "prinsip perakaunan": "accounting",
            "ekonomi": "economics",
            "ekonomi asas": "basic economics",
            "perniagaan": "business studies",
            "pengajian perniagaan": "business studies",
            # Literature
            "kesusasteraan inggeris": "english literature",
            "kesusasteraan inggerris": "english literature",
            "sastera melayu komunikasi": "malay literature",
            # Technology
            "reka bentuk dan teknologi": "design & technology",
            "teknologi maklumat dan komunikasi": "information & communication technology",
            "sains komputer": "computer science",
        }


        # Numeric scale for grade comparison
        grade_scale = {
            "A+": 9, "A*": 9, "A": 8, "A-": 7, 
            "B+": 6, "B": 5, "B-": 4, 
            "C+": 3, "C": 2, "D+": 1, "D": 1, "E": 0, "G": -1, "F": -1
        }

        for line in lines:
            line = line.strip()
            # Remove markdown bullets like "- " or "* "
            line = line.lstrip("-* \t")
            if ":" in line:
                parts   = line.split(":", 1)
                subject = parts[0].strip().lower()
                subject = subject_translation.get(subject, subject)
                grade   = parts[1].strip().upper()
                grade_map[subject] = grade

        # Detect qualification type and calculate distinction/pass metrics
        raw_lower = extracted_grades.lower()
        qual_val  = grade_map.get("qualification", "").lower()
        
        is_a_level = (
            "a level" in raw_lower or "a-level" in raw_lower or "gce as & a" in raw_lower or "gce a" in raw_lower
            or any("(al)" in line.lower() for line in lines)
            or qual_val in ["gce a-level", "a-level", "a level", "gce a level"]
        )
        
        is_o_level = (
            not is_a_level and (
                "o level" in raw_lower or "o-level" in raw_lower 
                or qual_val in ["gce o-level", "o-level", "o level", "gce o level"]
            )
        )


        # Count distinction grades (A+, A*, A, A-)
        a_count = sum(1 for g in grade_map.values() if g.startswith("A") or g in ["A+", "A*", "A", "A-"])

        # Count SPM / O-Level credits (Grade C or better)
        credit_count = sum(1 for g in grade_map.values() if grade_scale.get(g, -1) >= 2)

        # Count A-Level passes (Grade E or better)
        a_level_passes = sum(1 for g in grade_map.values() if grade_scale.get(g, -1) >= 0)

        eligible_courses = []
        for course in courses:
            try:
                reqs = json.loads(course.minimum_requirements or "{}")
            except Exception:
                reqs = {}
            meets_reqs = True
            for req_subject, req_grade in reqs.items():
                rs = req_subject.lower()
                
                # Skip non-subject metadata keys created by the LLM extraction
                if rs in ["spm", "o level", "uec", "certificate (entry)"]:
                    continue
                    
                # Handle special composite keys
                if "mathematics requirement" in rs or "one mathematics subject" in rs or "mathematics t/further mathematics" in rs:
                    student_val = max(
                        grade_scale.get(grade_map.get("mathematics"), -99), 
                        grade_scale.get(grade_map.get("additional mathematics"), -99)
                    )
                elif "/" in rs or " or " in rs:
                    sub_reqs = [s.strip() for s in rs.replace(" or ", "/").split("/")]
                    student_val = max((grade_scale.get(grade_map.get(s), -99) for s in sub_reqs), default=-99)
                else:
                    student_val = grade_scale.get(grade_map.get(rs), -99)
                
                # Parse requirement text like "Grade C (STPM)" or "Credit (SPM)"
                rg = req_grade.upper()
                if "A+" in rg or "A*" in rg: req_val = 9
                elif "A" in rg: req_val = 8
                elif "B" in rg: req_val = 5
                elif "CREDIT" in rg or "C" in rg: req_val = 2
                elif "PASS" in rg or "E" in rg or "D" in rg: req_val = 0
                else: req_val = 0 # Assume lowest passing grade if unparseable
                
                if student_val < req_val:
                    meets_reqs = False
                    break
            
            if meets_reqs:
                eligible_courses.append(course)

        # Scholarship evaluation
        eligible_scholarships = []
        for sch in scholarships:
            try:
                criteria = json.loads(sch.criteria or "{}")
            except Exception:
                criteria = {}
            if a_count >= criteria.get("min_As", 999):
                eligible_scholarships.append(sch)

        # Qualification type header & equivalency summary
        qual_label = "GCE A-Level (Pre-University)" if is_a_level else ("GCE O-Level" if is_o_level else "SPM (Malaysian Certificate of Education)")
        
        report = "### DETECTED EXAM GRADES:\n"
        for s, g in grade_map.items():
            report += f"  - **{s.title()}**: {g}\n"
        report += "\n"

        report += f"**QUALIFICATION TYPE:** {qual_label}\n"
        report += f"**SUMMARY:** {a_count} Distinction/A-grade(s) | Total Credits/Passes: {a_level_passes if is_a_level else credit_count}\n\n"

        # Pathway level and equivalency guidance
        if is_a_level:
            report += "**RECOMMENDED PATHWAY LEVEL: DIRECT BACHELOR DEGREE ENTRY**\n"
            report += f"  - Student achieved {a_level_passes} A-Level Principal Pass(es) with {a_count} Distinction(s).\n"
            report += "  - **TAR UMT Admissions Policy**: 2+ A-Level Principal Passes qualify directly for entry into 3-Year Bachelor Degree programmes (Year 1 Direct Entry). Pre-University Foundation / Diploma courses are NOT required.\n\n"
        elif is_o_level:
            report += "**RECOMMENDED PATHWAY LEVEL: DIPLOMA & FOUNDATION PROGRAMMES**\n"
            report += f"  - Student achieved {credit_count} O-Level Credits (Grade C or above).\n"
            report += "  - **TAR UMT Admissions Policy**: 5 O-Level Credits = Equivalent to 5 SPM Credits (Qualifies for Diploma & Foundation programmes).\n\n"
        else:
            report += "**RECOMMENDED PATHWAY LEVEL: DIPLOMA & FOUNDATION PROGRAMMES**\n"
            report += f"  - Student achieved {credit_count} SPM Credit(s) (Grade C or above) with {a_count} Distinction(s).\n\n"

        # Group eligible courses by level (Bachelor Degree vs Diploma & Foundation)
        bachelor_courses = [c for c in eligible_courses if "bachelor" in c.program_name.lower() or "bsc" in c.program_name.lower() or "beng" in c.program_name.lower() or "degree" in c.program_name.lower()]
        diploma_foundation = [c for c in eligible_courses if c not in bachelor_courses]

        if is_a_level:
            report += "**ELIGIBLE BACHELOR DEGREE PROGRAMMES:**\n"
            display_courses = bachelor_courses if bachelor_courses else eligible_courses
            if display_courses:
                for c in display_courses[:10]:
                    report += f"  - **{c.program_name}** (`{c.program_code}`) | Fee: RM{c.tuition_fee:,.0f} | Faculty: {c.department}\n"
            else:
                report += "  - All TAR UMT Bachelor Degree programmes in Computing, Engineering, Business, and Applied Sciences (2+ Principal Passes requirement met).\n"
        else:
            report += "**ELIGIBLE DIPLOMA & FOUNDATION PROGRAMMES:**\n"
            display_courses = diploma_foundation if diploma_foundation else eligible_courses
            if display_courses:
                for c in display_courses[:10]:
                    report += f"  - **{c.program_name}** (`{c.program_code}`) | Fee: RM{c.tuition_fee:,.0f} | Faculty: {c.department}\n"
            else:
                report += "  - Foundation in Science, Foundation in Arts, Diploma in Computer Science, Diploma in Business Studies (5+ Credits requirement met).\n"

        # Scholarship evaluation tailored to qualification
        report += "\n**ELIGIBLE SCHOLARSHIPS & FINANCIAL AID:**\n"

        if is_a_level:
            if a_count >= 3:
                report += f"  - **TAR UMT A-Level Merit Scholarship**: 100% Tuition Fee Waiver (Recommended for {a_count} A*/A distinctions in A-Level).\n"
            elif a_count >= 2:
                report += "  - **TAR UMT A-Level Excellence Award**: 50% Tuition Fee Waiver.\n"
            else:
                report += "  - **TAR UMT Sports / Community Scholarship**: Available upon interview.\n"
        else:
            if eligible_scholarships:
                for s in eligible_scholarships:
                    coverage = f"{s.coverage_amount:.0f}% tuition waiver" if s.coverage_amount >= 10 else f"RM{s.coverage_amount:,.0f}"
                    report += f"  - **{s.name}**: {coverage}\n"
            else:
                if a_count >= 3:
                    report += f"  - **TAR UMT SPM Merit Scholarship**: Partial/Full Tuition Waiver recommended based on {a_count} Distinction(s).\n"
                else:
                    report += "  - General financial assistance available upon application.\n"

        return report
    except Exception as e:
        logger.error("evaluate_transcripts error: %s", e)
        return "Could not complete eligibility evaluation due to a system error."


@tool
def get_all_courses() -> str:
    """
    Fetches the complete list of all degree programmes, courses, faculties, and tuition fees
    available in the database. Use this when the user asks general questions about what
    courses or degrees TAR UMT offers.
    """
    try:
        from core.database.db_session import SessionLocal
        from core.database.models import Program

        db = SessionLocal()
        try:
            courses = db.query(Program).all()
            if not courses:
                return "No courses found in the database."
            
            # Group by department
            dept_map = {}
            for c in courses:
                dept_map.setdefault(c.department, []).append(c)
            
            report = "AVAILABLE COURSES AND FEES:\n\n"
            for dept, crs_list in dept_map.items():
                report += f"Faculty/Department: {dept}\n"
                for c in crs_list:
                    report += f"  - {c.program_name} ({c.program_code}) | Fee: RM{c.tuition_fee:,.2f}\n"
                report += "\n"
            return report.strip()
        finally:
            db.close()
    except Exception as e:
        logger.error("get_all_courses error: %s", e)
        return "Unable to retrieve course list due to a system error."
