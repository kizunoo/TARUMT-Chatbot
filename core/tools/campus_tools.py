import os
import requests
import logging
from typing import List
from langchain_core.documents import Document
from langchain_core.tools import tool
import core.state as state

logger = logging.getLogger("campus_tools")

# Mapping of TAR UMT campus names → OpenWeatherMap city query strings
_CAMPUS_LOCATIONS: dict[str, tuple[str, str]] = {
    # campus value in DB    : (OWM city query,        display name)
    "kuala lumpur":          ("Setapak,MY",            "Kuala Lumpur (Setapak)"),
    "kl":                    ("Setapak,MY",            "Kuala Lumpur (Setapak)"),
    "setapak":               ("Setapak,MY",            "Kuala Lumpur (Setapak)"),
    "pahang":                ("Kuantan,MY",            "Pahang (Kuantan)"),
    "perak":                 ("Kampar,MY",             "Perak (Kampar)"),
    "johor":                 ("Johor Bahru,MY",        "Johor (Johor Bahru)"),
    "sabah":                 ("Kota Kinabalu,MY",      "Sabah (Kota Kinabalu)"),
    "penang":                ("George Town,MY",        "Penang (George Town)"),
}
_DEFAULT_LOCATION = ("Setapak,MY", "Kuala Lumpur (Setapak)")

def _dedupe_documents(docs: List[Document]) -> List[Document]:
    seen = set()
    unique: List[Document] = []
    for doc in docs:
        fp = doc.page_content[:300].strip()
        if fp not in seen:
            seen.add(fp)
            unique.append(doc)
    return unique


@tool
def search_knowledge_base(query: str) -> str:
    """
    Searches the TAR UMT internal knowledge base (indexed PDFs covering programmes,
    fees, entry requirements, campus facilities, regulations, and policies).
    Use this for any factual question about TAR UMT that does not require live data.
    IMPORTANT: If your initial specific query returns no useful information, you MUST call this tool again with broader keywords (e.g., "facilities" instead of "convenience store").

    Args:
        query: The specific question or search phrase to look up. Broad keywords often work better than full sentences.
    """
    if state._vectorstore is None:
        return "Knowledge base is not yet initialized."
    try:
        # Retrieve a tight top-4 — over-fetching bloats the LLM context window
        # and increases latency without improving answer quality. The 0.30
        # cosine-similarity floor ensures only genuinely relevant chunks pass
        # through to the LangGraph execution context.
        docs_and_scores = state._vectorstore.similarity_search_with_relevance_scores(query, k=4)
        if not docs_and_scores:
            return "No relevant documents found in the knowledge base."
        docs_and_scores.sort(key=lambda p: p[1], reverse=True)
        SIMILARITY_THRESHOLD = 0.30
        kept = [
            doc for doc, score in docs_and_scores
            if score >= SIMILARITY_THRESHOLD
        ]
        if not kept:
            # If nothing clears the threshold, fall back to the single best match
            kept = [docs_and_scores[0][0]]
        kept = _dedupe_documents(kept)
        result = "\n\n---\n\n".join(
            f"[Source: {os.path.basename(d.metadata.get('source','Unknown'))}]\n{d.page_content}"
            for d in kept[:4]
        )
        if len(result) > 1500:
            result = result[:1500] + "... [Context truncated programmatically for token optimization]"
        return result
    except Exception as e:
        return f"Knowledge base search error: {e}"


@tool
def get_live_campus_weather(campus: str = "") -> str:
    """
    Fetches the current weather for a TAR UMT campus location.
    Supported campus values: 'Kuala Lumpur', 'Pahang', 'Perak', 'Johor', 'Sabah'.
    If campus is not provided, defaults to Kuala Lumpur (Setapak).
    IMPORTANT: Always pass the user's campus from their profile (e.g. campus='Pahang').

    Args:
        campus: The campus name from the user's profile (e.g. 'Pahang', 'Perak', 'Johor', 'Sabah', 'Kuala Lumpur').
    """
    api_key = os.environ.get("OPENWEATHERMAP_API_KEY", "").strip()
    if not api_key or api_key == "your_openweathermap_key_here":
        return "Error: Weather API key is not configured on the server. Inform the user you cannot check the weather right now."

    city_query, display_name = _CAMPUS_LOCATIONS.get(
        campus.lower().strip(), _DEFAULT_LOCATION
    )

    try:
        resp = requests.get(
            "https://api.openweathermap.org/data/2.5/weather",
            params={"q": city_query, "appid": api_key, "units": "metric"},
            timeout=8,
        )
        resp.raise_for_status()
        data        = resp.json()
        weather     = data["weather"][0]["description"].capitalize()
        temp        = data["main"]["temp"]
        feels_like  = data["main"]["feels_like"]
        humidity    = data["main"]["humidity"]
        wind_speed  = data["wind"]["speed"]
        advisory    = ""
        if "rain" in weather.lower() or "thunderstorm" in weather.lower():
            advisory = " ☔ Bring an umbrella!"
        elif temp > 33:
            advisory = " ☀️ Very hot — stay hydrated!"
        return (
            f"Current Weather at TAR UMT {display_name} Campus:\n"
            f"  Condition:   {weather}{advisory}\n"
            f"  Temperature: {temp:.1f}°C (feels like {feels_like:.1f}°C)\n"
            f"  Humidity:    {humidity}%\n"
            f"  Wind Speed:  {wind_speed} m/s"
        )
    except Exception as e:
        return f"Error: Weather data is currently unavailable ({e}). Please apologize to the user and inform them that you cannot check the weather right now."


@tool
def get_recent_campus_events(time_filter: str = "recent") -> str:
    """
    Fetches campus events and social media posts synced from official TAR UMT
    Instagram and Facebook accounts. Use this when a user asks about live events,
    clubs, activities, announcements, or what is happening on campus.

    Args:
        time_filter: Controls which events to return. Must be one of:
            - 'this_week'  : Events happening this calendar week (Mon-Sun). Fetches posts
                             from the last 21 days since announcements are posted in advance.
            - 'next_week'  : Events happening next calendar week.
            - 'this_month' : Events happening this calendar month.
            - 'next_month' : Events happening next calendar month.
            - 'recent'     : The 15 most recent posts regardless of date (default).
    """
    try:
        from core.database.db_session import SessionLocal
        from core.database.models import CampusEvent
        from datetime import date, timedelta
        import re as _re

        db = SessionLocal()
        try:
            today = date.today()
            week_start = today - timedelta(days=today.weekday())  # Monday
            week_end   = week_start + timedelta(days=6)           # Sunday

            query = db.query(CampusEvent)

            if time_filter == "this_week":
                lookback = today - timedelta(days=21)
                query = query.filter(CampusEvent.date_posted >= lookback)
                target_start, target_end = week_start, week_end
                filter_label = f"THIS WEEK ({week_start.strftime('%d %b')} – {week_end.strftime('%d %b %Y')})"
                instruction = (
                    f"IMPORTANT: Only include events that are HAPPENING between "
                    f"{week_start.strftime('%d %b %Y')} and {week_end.strftime('%d %b %Y')}. "
                    "Read each post carefully to extract the actual event date. "
                    "Ignore posts about past events even if posted recently."
                )

            elif time_filter == "next_week":
                nw_start = week_start + timedelta(weeks=1)
                nw_end   = nw_start + timedelta(days=6)
                lookback = today - timedelta(days=21)
                query = query.filter(CampusEvent.date_posted >= lookback)
                target_start, target_end = nw_start, nw_end
                filter_label = f"NEXT WEEK ({nw_start.strftime('%d %b')} – {nw_end.strftime('%d %b %Y')})"
                instruction = (
                    f"IMPORTANT: Only include events that are HAPPENING between "
                    f"{nw_start.strftime('%d %b %Y')} and {nw_end.strftime('%d %b %Y')}. "
                    "Read each post carefully to extract the actual event date."
                )

            elif time_filter == "this_month":
                month_start = today.replace(day=1)
                if today.month == 12:
                    month_end = today.replace(year=today.year + 1, month=1, day=1) - timedelta(days=1)
                else:
                    month_end = today.replace(month=today.month + 1, day=1) - timedelta(days=1)
                lookback = month_start - timedelta(days=14)
                query = query.filter(CampusEvent.date_posted >= lookback)
                filter_label = f"THIS MONTH ({today.strftime('%B %Y')})"
                instruction = (
                    f"IMPORTANT: Only include events happening in {today.strftime('%B %Y')} "
                    f"(between {month_start.strftime('%d %b')} and {month_end.strftime('%d %b %Y')}). "
                    "Read each post carefully to extract the actual event date."
                )

            elif time_filter == "next_month":
                if today.month == 12:
                    nm_start = today.replace(year=today.year + 1, month=1, day=1)
                    nm_end   = nm_start.replace(month=2, day=1) - timedelta(days=1)
                else:
                    nm_start = today.replace(month=today.month + 1, day=1)
                    if today.month + 1 == 12:
                        nm_end = nm_start.replace(year=today.year + 1, month=1, day=1) - timedelta(days=1)
                    else:
                        nm_end = nm_start.replace(month=today.month + 2, day=1) - timedelta(days=1)
                lookback = today - timedelta(days=60)
                query = query.filter(CampusEvent.date_posted >= lookback)
                filter_label = f"NEXT MONTH ({nm_start.strftime('%B %Y')})"
                instruction = (
                    f"IMPORTANT: Only include events happening in {nm_start.strftime('%B %Y')} "
                    f"(between {nm_start.strftime('%d %b')} and {nm_end.strftime('%d %b %Y')}). "
                    "Read each post carefully to extract the actual event date."
                )

            else:
                query = query.order_by(CampusEvent.date_posted.desc()).limit(15)
                filter_label = "RECENT"
                instruction = (
                    "These are the most recently posted campus announcements. "
                    "Include all of them and present their content faithfully."
                )

            if time_filter != "recent":
                query = query.order_by(CampusEvent.date_posted.desc()).limit(20)

            events = query.all()

            if not events:
                readable = {
                    "this_week":  "this week",
                    "next_week":  "next week",
                    "this_month": "this month",
                    "next_month": "next month",
                    "recent":     "recently",
                }.get(time_filter, time_filter)
                return f"There are no campus posts found for {readable}. The database has no matching announcements."

            lines = [
                f"CAMPUS EVENTS — {filter_label} (from official social media):",
                f"Today is {today.strftime('%A, %d %B %Y')}. {instruction}\n"
            ]

            if time_filter in ("this_week", "next_week", "this_month", "next_month"):
                if time_filter == "this_week":
                    t_start, t_end = week_start, week_end
                elif time_filter == "next_week":
                    t_start = week_start + timedelta(weeks=1)
                    t_end   = t_start + timedelta(days=6)
                elif time_filter == "this_month":
                    t_start = today.replace(day=1)
                    t_end   = (today.replace(month=today.month % 12 + 1, day=1) - timedelta(days=1)) if today.month < 12 else today.replace(month=12, day=31)
                else:  # next_month
                    if today.month == 12:
                        t_start = today.replace(year=today.year + 1, month=1, day=1)
                    else:
                        t_start = today.replace(month=today.month + 1, day=1)
                    if t_start.month == 12:
                        t_end = t_start.replace(year=t_start.year + 1, month=1, day=1) - timedelta(days=1)
                    else:
                        t_end = t_start.replace(month=t_start.month + 1, day=1) - timedelta(days=1)

                MONTHS = {
                    "jan": 1, "feb": 2, "mar": 3, "apr": 4, "may": 5, "jun": 6,
                    "jul": 7, "aug": 8, "sep": 9, "oct": 10, "nov": 11, "dec": 12,
                    "january": 1, "february": 2, "march": 3, "april": 4, "june": 6,
                    "july": 7, "august": 8, "september": 9, "october": 10,
                    "november": 11, "december": 12
                }

                def _extract_event_dates(text, posted: date):
                    found = []
                    text_l = text.lower()
                    days_map = {"monday": 0, "tuesday": 1, "wednesday": 2, "thursday": 3,
                                "friday": 4, "saturday": 5, "sunday": 6}
                    for day_name, day_num in days_map.items():
                        if f"this {day_name}" in text_l:
                            diff = (day_num - posted.weekday()) % 7
                            found.append(posted + timedelta(days=diff))
                        if f"next {day_name}" in text_l:
                            diff = (day_num - posted.weekday()) % 7 + 7
                            found.append(posted + timedelta(days=diff))
                    if "tomorrow" in text_l:
                        found.append(posted + timedelta(days=1))

                    for m_name, m_num in MONTHS.items():
                        for match in _re.finditer(
                            rf"\b{m_name}\s+(\d{{1,2}})(?:\s*[-–]\s*(\d{{1,2}}))?\b",
                            text_l
                        ):
                            year = today.year
                            try:
                                d1 = date(year, m_num, int(match.group(1)))
                                found.append(d1)
                                if match.group(2):
                                    d2 = date(year, m_num, int(match.group(2)))
                                    found.append(d2)
                            except ValueError:
                                pass
                        for match in _re.finditer(
                            rf"\b(\d{{1,2}})(?:\s*[-–]\s*(\d{{1,2}}))?\s+{m_name}\b",
                            text_l
                        ):
                            year = today.year
                            try:
                                d1 = date(year, m_num, int(match.group(1)))
                                found.append(d1)
                                if match.group(2):
                                    d2 = date(year, m_num, int(match.group(2)))
                                    found.append(d2)
                            except ValueError:
                                pass
                    return found

                for ev in events:
                    posted_date = ev.date_posted.date() if ev.date_posted else today
                    extracted   = _extract_event_dates(ev.post_text or "", posted_date)
                    source_clean = ev.source.replace("instagram_", "IG: @").replace("facebook_", "FB: ")
                    keywords     = f" [{ev.extracted_keywords}]" if ev.extracted_keywords else ""
                    post_date_str = ev.date_posted.strftime("%d %b %Y (%A)") if ev.date_posted else "Unknown"

                    if extracted:
                        in_range = [d for d in extracted if t_start <= d <= t_end]
                        if in_range:
                            date_tags = ", ".join(d.strftime("%d %b %Y") for d in in_range)
                            lines.append(
                                f"── [INCLUDE — event date(s): {date_tags}] Posted: {post_date_str} | {source_clean}{keywords}\n"
                                f"{ev.post_text[:500]}\n"
                                + (f"Link: {ev.post_url}" if ev.post_url else "")
                            )
                    else:
                        if time_filter not in ("this_week", "next_week"):
                            lines.append(
                                f"── [DATE UNCLEAR — include only if context suggests {filter_label}] Posted: {post_date_str} | {source_clean}{keywords}\n"
                                f"{ev.post_text[:500]}\n"
                                + (f"Link: {ev.post_url}" if ev.post_url else "")
                            )

                if len(lines) <= 2:
                    for ev in events:
                        if ev.date_posted:
                            posted = ev.date_posted.date()
                            if t_start <= posted <= t_end:
                                post_date_str = ev.date_posted.strftime("%d %b %Y (%A)")
                                source_clean = ev.source.replace("instagram_", "IG: @").replace("facebook_", "FB: ")
                                keywords = f" [{ev.extracted_keywords}]" if ev.extracted_keywords else ""
                                lines.append(
                                    f"── Posted: {post_date_str} | {source_clean}{keywords}\n"
                                    f"{ev.post_text[:500]}\n"
                                    + (f"Link: {ev.post_url}" if ev.post_url else "")
                                )
                if len(lines) <= 2:
                    return (
                        f"There are no campus posts or events found for {filter_label.lower()}. "
                        "No announcements were posted in this period."
                    )
            else:
                for ev in events:
                    date_str = ev.date_posted.strftime("%d %b %Y (%A)") if ev.date_posted else "Date unknown"
                    source_clean = ev.source.replace("instagram_", "IG: @").replace("facebook_", "FB: ")
                    keywords = f" [{ev.extracted_keywords}]" if ev.extracted_keywords else ""
                    lines.append(
                        f"── Posted: {date_str} | {source_clean}{keywords}\n"
                        f"{ev.post_text[:500]}\n"
                        + (f"Link: {ev.post_url}" if ev.post_url else "")
                    )

            return "\n\n".join(lines)
        finally:
            db.close()
    except Exception as e:
        logger.error("get_recent_campus_events error: %s", e)
        return "Unable to retrieve campus events due to a system error."
