from core.tools.academic_tools import evaluate_transcripts_for_courses_and_scholarships, get_all_courses
from core.tools.student_tools import get_student_records
from core.tools.campus_tools import search_knowledge_base, get_live_campus_weather, get_recent_campus_events
from core.tools.scraping_tools import (
    get_muet_examination_details,
    get_website_news_and_events,
    search_and_read_tarumt_website,
    fallback_web_search,
    scrape_tarumt_about_info_live
)
from core.tools.admin_tools import analyze_global_chat_logs

ALL_TOOLS = [
    search_knowledge_base,
    evaluate_transcripts_for_courses_and_scholarships,
    get_muet_examination_details,
    get_website_news_and_events,
    get_student_records,
    get_live_campus_weather,
    search_and_read_tarumt_website,
    fallback_web_search,
    get_all_courses,
    get_recent_campus_events,
    scrape_tarumt_about_info_live,
    analyze_global_chat_logs,
]

