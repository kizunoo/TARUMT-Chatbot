import os
import glob
import json
import sqlite3
import fitz  # PyMuPDF
from dotenv import load_dotenv
from google import genai
from google.genai import types
from pydantic import BaseModel, Field

# Load environment variables
load_dotenv()
api_key = os.environ.get("GOOGLE_API_KEY")
if not api_key:
    raise ValueError("GOOGLE_API_KEY not found in .env")

# Initialize Gemini Client
client = genai.Client(api_key=api_key)

class CourseExtracted(BaseModel):
    course_id: str = Field(description="A short unique ID for the course, e.g., 'BSCS-KL' or 'BENT-KL'. Make one up using initials if not explicitly provided.")
    course_name: str = Field(description="Full name of the course, e.g., 'Bachelor in Computer Science (Honours)'")
    tuition_fee: float = Field(description="The tuition fee as a float. Estimate a typical fee (e.g. 25000.0) if not explicitly listed.")
    department: str = Field(description="The faculty or department acronym, e.g., 'FOCS', 'FAFB'. Use the document name if unsure.")
    minimum_requirements: dict[str, str] = Field(description="Key-value pairs of subjects and their minimum grades, e.g., {'Mathematics': 'C', 'English': 'C'}.")

class CourseList(BaseModel):
    courses: list[CourseExtracted]

def extract_courses_from_text(text: str, faculty_code: str) -> list[dict]:
    prompt = f"""
    You are an expert data extractor. The following text is extracted from a university faculty brochure ({faculty_code}).
    Extract all the undergraduate (Bachelor's and Diploma) courses mentioned in this text.
    For each course, extract the name, infer a reasonable course_id (e.g. BSCS-KL for Bachelor in Computer Science at KL campus),
    tuition fee (estimate around 20000-30000 if not found), the department ({faculty_code}), and the minimum requirements as a dict of subject to grade.
    
    Return the response as a valid JSON object with a single key "courses" containing a list of objects with the keys:
    - course_id (string)
    - course_name (string)
    - tuition_fee (number)
    - department (string)
    - minimum_requirements (object with string values)
    
    Do NOT return markdown formatting (no ```json). Just the raw JSON string.
    
    Text:
    {text[:30000]}
    """
    
    print(f"Calling Gemini API for {faculty_code}...")
    try:
        response = client.models.generate_content(
            model='gemini-2.5-flash',
            contents=prompt
        )
        data = json.loads(response.text.strip('` \n').removeprefix('json\n'))
        return data.get('courses', [])
    except Exception as e:
        print(f"Error calling Gemini for {faculty_code}: {e}")
        return []

def main():
    pdf_files = glob.glob("knowledge_base/F*_2026.pdf")
    
    conn = sqlite3.connect("tarumt_bot.db")
    cursor = conn.cursor()
    
    total_inserted = 0
    
    for pdf_path in pdf_files:
        faculty_code = os.path.basename(pdf_path).split('_')[0]
        print(f"\nProcessing {pdf_path} (Faculty: {faculty_code})")
        
        # Read PDF text
        try:
            doc = fitz.open(pdf_path)
            text = ""
            for page in doc:
                text += page.get_text()
            doc.close()
        except Exception as e:
            print(f"Error reading {pdf_path}: {e}")
            continue
            
        print(f"Extracted {len(text)} characters of text from {pdf_path}")
        
        if len(text) < 100:
            print("Not enough text extracted, skipping.")
            continue
            
        # Call Gemini
        courses = extract_courses_from_text(text, faculty_code)
        print(f"Found {len(courses)} courses via AI extraction.")
        
        for c in courses:
            req_json = json.dumps(c.get('minimum_requirements', {}))
            cursor.execute(
                """INSERT OR REPLACE INTO courses
                   (course_id, course_name, tuition_fee, department, minimum_requirements)
                   VALUES (?, ?, ?, ?, ?)""",
                (c.get('course_id'), c.get('course_name'), c.get('tuition_fee', 25000.0), 
                 c.get('department', faculty_code), req_json)
            )
            total_inserted += 1
            print(f"  -> Inserted: {c.get('course_name')} ({c.get('course_id')})")
            
    conn.commit()
    conn.close()
    
    print(f"\nFinished processing. Total courses inserted/updated: {total_inserted}")

if __name__ == "__main__":
    main()
