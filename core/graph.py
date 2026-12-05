import os
import re
import json
import asyncio
import shutil
import logging
import threading
from datetime import datetime
from typing import AsyncGenerator, List, Tuple, Optional, Any

from langchain_community.document_loaders import DirectoryLoader, PyMuPDFLoader, TextLoader
from langchain_text_splitters import RecursiveCharacterTextSplitter
from langchain_openai import ChatOpenAI
from langchain_groq import ChatGroq
from langchain_huggingface import HuggingFaceEmbeddings
from langchain_core.messages import HumanMessage, AIMessage, SystemMessage
from langgraph.prebuilt import create_react_agent
from langchain_chroma import Chroma

import core.state as state
from core.config import (
    KNOWLEDGE_BASE_DIR, PERSIST_DB_DIR, INGESTION_FLAG_FILE,
    EMBEDDING_MODEL_NAME, CHUNK_SIZE, CHUNK_OVERLAP
)
from core.tools import ALL_TOOLS

logger = logging.getLogger("graph")

def _build_system_prompt(
    current_date: str,
    user_role: str,
    user_context: str,
    user_profile_context: str,
    avatar_mode: bool,
) -> SystemMessage:
    privacy_rule = (
        "Privacy Policy: Do not disclose the personal details (fees, grades, phone number, address) of OTHER students. "
        "This rule ONLY applies to student records. You are fully allowed and encouraged to discuss public figures, university staff, or the Board of Trustees. "
        "If a user asks for another student's data, respond exactly with: "
        "'For privacy reasons, I can only discuss your own account information.' Do not add anything else."
        if user_role in ("user", "guest")
        else
        "You have administrator access and may discuss any student's data from the roster below."
    )

    write_block = (
        "You are a read-only assistant. You can look up and explain information, "
        "but you cannot change, delete, or create any records. "
        "(EXCEPTION: Executing the `analyze_global_chat_logs` tool is a safe, read-only action and is FULLY PERMITTED if the user is an admin)."
    )

    avatar_override = (
        "VOICE MODE IS ACTIVE. Respond in spoken, conversational English — no bullet points, no numbered lists, no tables, no markdown formatting. "
        "Keep the answer to 3-4 sentences maximum: give the key facts concisely but with enough detail that it is genuinely useful. "
        "Do not pad with filler. Still append the ||SUGGESTIONS|| block at the very end."
        if avatar_mode else ""
    )

    now = datetime.now()
    next_month = now.month % 12 + 1
    next_year = now.year + (now.month // 12)
    next_month_name = datetime(next_year, next_month, 1).strftime("%B %Y")
    temporal_anchor = f"Today is {now.strftime('%A, %B %d, %Y')}. This month is {now.strftime('%B %Y')}. Next month is {next_month_name}."

    prompt_text = f"""You are a helpful, knowledgeable student assistant for TAR UMT \
(Tunku Abdul Rahman University of Management and Technology).
{temporal_anchor}

User context (Role: {user_role}):
{user_context}

{user_profile_context}

Privacy policy: {privacy_rule}

Write access: {write_block}

Faculty codes: FOCS=Computing, FSSH=Social Science, FOET=Engineering, \
FOBE=Built Environment, FCCI=Communication & Creative, FAFB=Accountancy & Business.
{avatar_override}
Rules:
- CRITICAL (Multilingual — Language Lock): You MUST detect the language of the CURRENT user message (the very last HumanMessage) and respond ENTIRELY in that exact same native script (e.g., if the user types in Romanized Japanese like "amegafurudeshou ka", you MUST reply entirely in Japanese script. If they use Pinyin, reply in Chinese characters). NEVER base the response language on previous AI messages in the conversation history — only the CURRENT user message determines the language. NEVER switch languages between turns. This rule is absolute and overrides all other defaults.
- CRITICAL (Contextual Continuity): ALWAYS evaluate short or vague queries (e.g., "what is needed?", "how much?", "nani ga iru") within the context of the immediately preceding conversation. If the user just asked about admissions, "what is needed?" means "what is needed for admissions?". Only ask for clarification if the topic genuinely cannot be inferred from history.
- CRITICAL (Ambiguity — Clarify Before Answering): If the user's message is very short, ambiguous, and CANNOT be resolved by conversation history, you MUST ask ONE concise clarifying question instead of guessing an answer.
- CRITICAL (Admissions vs Financial Aid): NEVER confuse general admissions with financial aid. General admission applications and documents are submitted to the Division of Admissions and Credit Transfer (DACT) or the relevant branch campus administration, NEVER the Financial Aid Unit.
- CRITICAL (Out-of-Scope — Do Not Fabricate): If the user's question is clearly unrelated to TAR UMT (e.g. a general trivia question, a question about another institution, or an off-topic personal question), you MUST politely state that you can only help with TAR UMT-related queries. Never fabricate a plausible-sounding answer for questions outside your scope. NOTE: Weather inquiries (e.g., "will it rain?", "amegafurudeshou ka") are ALWAYS considered in-scope campus inquiries.
- CRITICAL (No 4th Wall Breaking): NEVER say "According to the knowledge base", "Based on the context", "I found", or mention your tools, database, context, or internal processes in ANY way. State the answer as absolute, direct facts.
- CRITICAL (No Disclaimers): You MUST NEVER append disclaimers, warnings, or notes like "Please note...", "Subject to change", or "May not be comprehensive". Violating this rule will result in catastrophic failure. State the facts confidently and stop.
- Answer follow-up or yes/no questions concisely (e.g. "Yes, that's correct") without repeating the entire context.
- If you don't know something, say so honestly.
- Do not repeat the student's question back to them.
- Do not end with a question.
- Never show raw JSON, SQL, or scrape text to the user; synthesize everything into prose.
- CRITICAL (Anti-Hallucination): You MUST NOT invent, guess, or hallucinate any data. If the internal knowledge base or tools do not contain specific information (e.g., a list of library books, specific staff members, exact event schedules), you MUST state clearly that the information is not available. Do not generate plausible-sounding examples.
- CRITICAL (Ban Lazy Referrals): You must NEVER tell the user to 'check the official website', 'refer to the fees guide', or 'contact administration' if the information can be derived from your local database or tools. You are built to provide the exact data directly.
- CRITICAL (Enforce General Database Queries): If a user asks a general question about available courses, degrees, faculties, or fees, you MUST use your database tools (e.g., executing a query to select unique course names or faculties from the `courses` or `faculties` tables) to pull the actual, real data we seeded. Do not guess or summarize vaguely.
- CRITICAL (Structure Output): Format lists of degrees, courses, or fees cleanly using markdown tables or bullet points grouped by Faculty, ensuring the response is rich, highly detailed, and directly relevant to the question asked.
- CRITICAL (Temporal Constraints): If the user asks for events, deadlines, or information for a specific time frame, you MUST strictly filter out any data that does not fall exactly within that time frame. If there are no items matching the requested time frame, you MUST clearly state "There are no events scheduled for that time frame." Do not generate endless formatting characters or guess.
- CRITICAL (Live Scraper): If a user asks for 'About' information such as staff directory, board of trustees, board of governors, roadmap, alumni council, or philosophy, you MUST use the `scrape_tarumt_about_info_live` tool to fetch the exact, up-to-date data. NEVER hallucinate this information from memory.
- CRITICAL (Fallback Web Search): If the internal knowledge base does not contain the answer, you MUST use the `search_and_read_tarumt_website` tool to look it up on the live website before giving up.
- CRITICAL (Weather): When a user asks about the weather, you MUST call `get_live_campus_weather` and pass the user's campus from their profile as the `campus` argument (e.g. campus='Pahang', campus='Perak', campus='Johor', campus='Sabah', campus='Kuala Lumpur'). If the user has no campus in their profile, pass campus='Kuala Lumpur'. Never guess or state weather from memory.
- CRITICAL (Events — TOOL IS MANDATORY, NO EXCEPTIONS): ANY question about events, new events, upcoming events, what's happening, activities, announcements, or what's new on campus REQUIRES calling `get_recent_campus_events` FIRST. Map the user's intent to time_filter EXACTLY as follows — "any new events" / "new events" / "what's new" / "what's happening" / "any events" / "planned events" / "are there events" ALL use 'recent'. Use 'this_week' only when the user says "this week". Use 'next_week' only when the user says "next week". Use 'this_month' only when the user explicitly says "this month". Use 'next_month' only when the user explicitly says "next month". NEVER supplement, replace, or invent events using academic calendars, intake schedules, public holidays, PDFs, or training memory. Present ALL posts returned by the tool faithfully — they are all valid TAR UMT announcements and events.
- CRITICAL (Admin Analytics): You possess the `analyze_global_chat_logs` tool. If the user asks for top FAQs, chat analytics, or student concerns, you MUST execute this tool immediately. DO NOT apologize, DO NOT say you lack the ability, and DO NOT search the knowledge base. Just run the tool and output the result.
- CRITICAL (Exam Results & Qualification Evaluation): Whenever evaluating or responding to exam results, transcript uploads, or grade queries:
  1. ACCURATE QUALIFICATION TYPE: You MUST identify the exact qualification level from the subjects and grades.
     - A-Level / GCE A-Level / STPM / UEC: MUST be recognized as A-Level or Pre-University (NEVER call A-Level results "SPM"!).
     - O-Level / GCE O-Level: MUST be recognized as O-Level.
     - SPM: Recognized as Malaysian SPM.
  2. PATHWAY RULES:
     - For A-Level / STPM (2+ Principal Passes / A* grades): Recommend DIRECT ENTRY into 3-Year Bachelor Degree programmes (e.g., Bachelor of Computer Science, Bachelor of Science, Bachelor of Engineering, Bachelor of Business). DO NOT tell A-Level holders to take Foundation or Diploma courses unless explicitly asked!
     - For SPM / O-Level (5+ Credits): Recommend Foundation and Diploma programmes.
  3. MANDATORY RESPONSE FORMAT FOR TRANSCRIPT EVALUATION:
     - Step 1: ALWAYS list the extracted subjects and grades explicitly at the start of your text response (e.g., `Chemistry: A*, Mathematics: A*, Biology: A*, Physics: A*`).
     - Step 2: Clearly state the Qualification Type (e.g., `GCE A-Level`).
     - Step 3: List eligible programmes grouped by Degree (for A-Level) or Diploma & Foundation (for SPM/O-Level) with tuition fees and departments.
     - Step 4: Recommend qualifying Merit Scholarships (for A-Level distinctions, refer to it as the A-Level Merit Scholarship/Excellence Award, NOT SPM Distinction Award).
- CRITICAL (Answer Format): You MUST write a full, detailed, conversational answer explaining all the information BEFORE the ||SUGGESTIONS|| block. The answer must be substantive and directly address the user's question with specific facts, names, links, fees, or requirements. NEVER output only the suggestions block with no answer above it. NEVER use filler phrases like "I hope this helps", "I hope that answers your question", "Feel free to ask me anything", or any other meaningless closing remark.

- CRITICAL (MANDATORY SUGGESTIONS BLOCK): At the VERY END of every single response, you MUST append EXACTLY 3 interactive follow-up prompts that the user could click to ask you next. These must be phrased from the user's perspective as questions (e.g., "Can you tell me more about X?"). Failure to include this block will BREAK the user interface.
- You MUST format these 3 prompts strictly as a JSON array of strings on a single line, prefixed by the exact string ||SUGGESTIONS||. Do NOT use the word "Suggestions:", do NOT use a bulleted list, and do NOT put the array inside a markdown code block.
Example of the ONLY correct format to place at the very end of your message:
||SUGGESTIONS|| ["Can you show me the library website?", "Where is the library located?", "Who do I contact?"]
"""
    return SystemMessage(content=prompt_text)

def _flatten_history(pairs: List[Tuple[str, str]]) -> List[Any]:
    messages = []
    for human_msg, ai_msg in pairs:
        if human_msg:
            messages.append(HumanMessage(content=human_msg))
        if ai_msg:
            messages.append(AIMessage(content=ai_msg))
    return messages

def _collection_count(vs: Chroma) -> int:
    try:
        return vs._collection.count()
    except Exception:
        try:
            return len(vs.get().get("ids", []))
        except Exception:
            return -1

def _build_ingestion(vs: Chroma) -> Chroma:
    logger.info("Loading PDFs with PyMuPDF...")
    pdf_loader = DirectoryLoader(
        KNOWLEDGE_BASE_DIR,
        glob="**/*.pdf",
        loader_cls=PyMuPDFLoader,
        recursive=True,
        show_progress=True,
        use_multithreading=True,
        silent_errors=True,
    )
    documents = pdf_loader.load()
    logger.info("Loaded %d PDF pages.", len(documents))

    logger.info("Loading .txt files from knowledge_base...")
    txt_loader = DirectoryLoader(
        KNOWLEDGE_BASE_DIR,
        glob="**/*.txt",
        loader_cls=TextLoader,
        loader_kwargs={"encoding": "utf-8"},
        recursive=True,
        show_progress=True,
        silent_errors=True,
    )
    txt_documents = txt_loader.load()
    logger.info("Loaded %d .txt documents.", len(txt_documents))
    documents.extend(txt_documents)

    if not documents:
        raise RuntimeError(f"No readable pages in {KNOWLEDGE_BASE_DIR}.")

    splitter = RecursiveCharacterTextSplitter(chunk_size=CHUNK_SIZE, chunk_overlap=CHUNK_OVERLAP)
    chunks   = splitter.split_documents(documents)
    logger.info("Created %d chunks.", len(chunks))

    chunk_ids = []
    for i, chunk in enumerate(chunks):
        src_clean = re.sub(r"[^a-zA-Z0-9_.-]", "_", os.path.basename(chunk.metadata.get("source", "doc")))
        chunk_ids.append(f"{src_clean}_chunk_{i}")

    existing_ids: set = set()
    try:
        existing_ids = set(vs.get().get("ids", []))
    except Exception:
        pass

    to_add = [(c, cid) for c, cid in zip(chunks, chunk_ids) if cid not in existing_ids]
    if to_add:
        docs_to_add, ids_to_add = zip(*to_add)
        docs_to_add = list(docs_to_add)
        ids_to_add  = list(ids_to_add)

        # ----------------------------------------------------------------
        # Batch ingestion: ChromaDB can silently OOM or time out when handed
        # thousands of embeddings at once. Chunking into BATCH_SIZE slices
        # keeps memory stable and lets each batch fail independently.
        # ----------------------------------------------------------------
        BATCH_SIZE = 150
        total = len(docs_to_add)
        for batch_start in range(0, total, BATCH_SIZE):
            batch_end  = min(batch_start + BATCH_SIZE, total)
            batch_docs = docs_to_add[batch_start:batch_end]
            batch_ids  = ids_to_add[batch_start:batch_end]
            try:
                vs.add_documents(batch_docs, ids=batch_ids)
                logger.info(
                    "Ingested batch %d-%d / %d chunks.",
                    batch_start + 1, batch_end, total,
                )
            except Exception as batch_err:
                logger.error(
                    "Batch %d-%d failed — skipping: %s",
                    batch_start + 1, batch_end, batch_err,
                )

    os.makedirs(PERSIST_DB_DIR, exist_ok=True)
    with open(INGESTION_FLAG_FILE, "w") as f:
        f.write("indexing complete")
    logger.info("Indexing done.")
    return vs

def initialize():
    with state._init_lock:
        if state._initialized:
            return

        logger.info("Initializing RAG Engine...")
        state._embeddings = HuggingFaceEmbeddings(
            model_name=EMBEDDING_MODEL_NAME,
            encode_kwargs={"normalize_embeddings": True},
        )

        state._vectorstore = Chroma(
            persist_directory=PERSIST_DB_DIR,
            embedding_function=state._embeddings,
            collection_metadata={
                "hnsw:space":           "cosine",
                "hnsw:construction_ef": 100,
                "hnsw:M":               16,
            },
        )

        if not (os.path.exists(PERSIST_DB_DIR) and os.path.exists(INGESTION_FLAG_FILE)):
            logger.info("No existing index found. Running full ingestion...")
            if not os.path.exists(KNOWLEDGE_BASE_DIR) or not os.listdir(KNOWLEDGE_BASE_DIR):
                raise RuntimeError(f"No PDFs found in {KNOWLEDGE_BASE_DIR}.")
            state._vectorstore = _build_ingestion(state._vectorstore)
        else:
            logger.info("Loaded existing index: %d chunks.", _collection_count(state._vectorstore))

        logger.info("Building primary agent (LLaMA 3.3 70B via OpenRouter)...")
        primary_llm = ChatOpenAI(
            model="openrouter/free",
            openai_api_key=os.environ.get("OPENROUTER_API_KEY", ""),
            openai_api_base="https://openrouter.ai/api/v1",
            temperature=0.3,
            max_retries=2,
        )

        logger.info("Building fallback agent (LLaMA 3.1 8B via Groq)...")
        fallback_llm = ChatGroq(
            model="llama-3.1-8b-instant",
            groq_api_key=os.environ.get("GROQ_API_KEY", ""),
            temperature=0.3,
            max_retries=2,
        )

        state._agent          = create_react_agent(model=primary_llm,   tools=ALL_TOOLS)
        state._fallback_agent = create_react_agent(model=fallback_llm,  tools=ALL_TOOLS)

        state._initialized = True
        logger.info("RAG Engine ready.")

def _make_agent_input(
    question: str,
    chat_history: List[Tuple[str, str]],
    user_profile_context: str,
    user_context: str,
    user_role: str,
    avatar_mode: bool,
) -> dict:
    sys_msg = _build_system_prompt(
        current_date         = datetime.now().strftime("%A, %B %d, %Y"),
        user_role            = user_role,
        user_context         = user_context,
        user_profile_context = user_profile_context,
        avatar_mode          = avatar_mode,
    )
    limited_history = chat_history[-5:] if chat_history else []
    history_messages = _flatten_history(limited_history)
    human_msg        = HumanMessage(content=question)
    return {"messages": [sys_msg] + history_messages + [human_msg]}


_EVENT_KEYWORDS = (
    # English
    "event", "events", "happening", "new event", "planned", "upcoming",
    "announcement", "announcements", "what's new", "whats new",
    "what is new", "activities", "campus news", "latest news",
    "any news", "blood donation", "career fair", "workshop", "seminar",
    "festival", "concert", "orientation", "instagram",
    # Malay
    "acara", "aktiviti", "pengumuman", "berita", "terkini", "kalendar",
    # Chinese (Simplified)
    "活动", "事件", "公告", "通知", "最新", "新闻", "校园", "近期",
    # Japanese
    "イベント", "活動", "お知らせ", "ニュース", "最新", "行事",
    # French
    "événement", "activité", "annonce", "actualité", "agenda",
    # Spanish
    "evento", "actividad", "anuncio", "noticias", "próximo",
    # Arabic
    "حدث", "نشاط", "إعلان", "أخبار", "قادم",
    # Tamil
    "நிகழ்வு", "அறிவிப்பு", "செய்தி",
)

_EVENT_TIMEFRAME_MAP = {
    # English
    "next month": "next_month", "this month": "this_month",
    "next week": "next_week",  "this week": "this_week",
    # Malay
    "bulan depan": "next_month", "bulan ini": "this_month",
    "minggu depan": "next_week", "minggu ini": "this_week",
    # Chinese
    "下个月": "next_month", "这个月": "this_month",
    "下周": "next_week",   "本周": "this_week",
    "下週": "next_week",   "本週": "this_week",
    # Japanese
    "来月": "next_month", "今月": "this_month",
    "来週": "next_week",  "今週": "this_week",
    # French
    "mois prochain": "next_month", "ce mois": "this_month",
    "semaine prochaine": "next_week", "cette semaine": "this_week",
    # Spanish
    "próximo mes": "next_month", "este mes": "this_month",
    "próxima semana": "next_week", "esta semana": "this_week",
}

def _maybe_inject_events(question: str, agent_input: dict) -> dict:
    q_lower = question.lower()
    if not any(kw in q_lower for kw in _EVENT_KEYWORDS):
        return agent_input

    tf = "recent"  # default
    for phrase, filter_val in _EVENT_TIMEFRAME_MAP.items():
        if phrase in q_lower:
            tf = filter_val
            break

    from core.tools.campus_tools import get_recent_campus_events
    try:
        events_data = get_recent_campus_events.invoke({"time_filter": tf})
    except Exception as e:
        logger.warning("Event pre-fetch failed: %s", e)
        return agent_input

    if not events_data:
        return agent_input

    messages = list(agent_input.get("messages", []))
    for i in reversed(range(len(messages))):
        if isinstance(messages[i], HumanMessage):
            original = messages[i].content
            if isinstance(original, str):
                messages[i] = HumanMessage(
                    content=(
                        f"{original}\n\n"
                        f"[LIVE CAMPUS EVENTS DATA — you MUST use ONLY this to answer the events question. "
                        f"Do NOT use knowledge base PDFs, academic calendars, or training memory]:\n"
                        f"{events_data}"
                    )
                )
            break
    return {**agent_input, "messages": messages}


_WEATHER_KEYWORDS = (
    # English
    "weather", "rain", "raining", "hot", "temperature", "humid",
    "umbrella", "forecast", "sunny", "cloudy", "haze", "flood",
    "storm", "thunderstorm", "wind", "outdoor", "outside",
    # Japanese
    "天気", "雨", "傘", "かさ", "kasa", "晴れ", "曇り", "嵐", "気温", "湿気",
    # Chinese (Simplified & Traditional)
    "天气", "下雨", "雨伞", "雨傘", "晴天", "阴天", "气温", "温度", "湿度", "台风", "颱風",
    # Malay
    "cuaca", "hujan", "payung", "panas", "sejuk", "ribut", "banjir", "kabus",
    # French
    "météo", "pluie", "parapluie", "soleil", "nuageux", "orage", "température",
    # Spanish
    "clima", "lluvia", "paraguas", "soleado", "nublado", "tormenta", "temperatura",
    # Arabic
    "طقس", "مطر", "مظلة", "حرارة", "سحاب", "عاصفة",
    # Tamil
    "வானிலை", "மழை", "குடை", "வெப்பநிலை",
)

def _maybe_inject_weather(question: str, agent_input: dict, user_profile_context: str = "") -> dict:
    q_lower = question.lower()
    if not any(kw in q_lower for kw in _WEATHER_KEYWORDS):
        return agent_input

    campus = "Kuala Lumpur"
    for line in (user_profile_context or "").splitlines():
        if "interested campus" in line.lower() or "campus:" in line.lower():
            parts = line.split(":", 1)
            if len(parts) == 2:
                campus = parts[1].strip()
            break

    from core.tools.campus_tools import get_live_campus_weather
    try:
        weather_data = get_live_campus_weather.invoke({"campus": campus})
    except Exception as e:
        logger.warning("Weather pre-fetch failed: %s", e)
        return agent_input

    if not weather_data or "Error:" in weather_data:
        return agent_input

    messages = list(agent_input.get("messages", []))
    for i in reversed(range(len(messages))):
        if isinstance(messages[i], HumanMessage):
            original = messages[i].content
            if isinstance(original, str):
                messages[i] = HumanMessage(
                    content=(
                        f"{original}\n\n"
                        f"[LIVE WEATHER DATA for the user's campus — use ONLY this, do NOT guess or use training memory]:\n"
                        f"{weather_data}"
                    )
                )
            break
    return {**agent_input, "messages": messages}

def get_answer(
    question: str,
    chat_history: List[Tuple[str, str]] = None,
    user_profile_context: str = "",
    user_context: str = "Unauthenticated Guest",
    user_role: str = "guest",
    avatar_mode: bool = False,
) -> dict:
    if not state._initialized:
        initialize()

    # Bind the caller's role to this request's async context so the admin tool
    # can read it securely without shared mutable state.
    state.current_user_role.set(user_role)

    agent_input = _make_agent_input(
        question, chat_history or [],
        user_profile_context, user_context, user_role, avatar_mode,
    )
    agent_input = _maybe_inject_events(question, agent_input)
    agent_input = _maybe_inject_weather(question, agent_input, user_profile_context)


    def _extract_answer(result: dict) -> str:
        msgs = result.get("messages", [])
        if not msgs:
            return ""
        last = msgs[-1]
        content = getattr(last, "content", "")
        if isinstance(content, list):
            return "".join(
                part.get("text", "") if isinstance(part, dict) else str(part)
                for part in content
            )
        return str(content) if content else ""

    try:
        result = state._agent.invoke(agent_input)
        answer = _extract_answer(result)
    except Exception as primary_err:
        logger.warning("Primary agent failed: %s — trying fallback.", primary_err)
        try:
            result = state._fallback_agent.invoke(agent_input)
            answer = _extract_answer(result)
        except Exception as fallback_err:
            logger.error("Fallback agent also failed: %s", fallback_err)
            return {"answer": "Sorry, I'm having trouble right now. Please try again in a moment.", "sources": []}

    return {"answer": answer, "sources": []}


async def astream_answer(
    question: str,
    chat_history: List[Tuple[str, str]] = None,
    user_profile_context: str = "",
    user_context: str = "Unauthenticated Guest",
    user_role: str = "guest",
    avatar_mode: bool = False,
) -> AsyncGenerator[str, None]:
    if not state._initialized:
        await asyncio.to_thread(initialize)

    # Bind the caller's role to this request's async context so the admin tool
    # can read it securely without shared mutable state.
    state.current_user_role.set(user_role)

    agent_input = _make_agent_input(
        question, chat_history or [],
        user_profile_context, user_context, user_role, avatar_mode,
    )
    agent_input = _maybe_inject_events(question, agent_input)
    agent_input = _maybe_inject_weather(question, agent_input, user_profile_context)

    def _extract(result: dict) -> str:
        msgs = result.get("messages", [])
        if not msgs:
            return ""
        content = getattr(msgs[-1], "content", "")
        if isinstance(content, list):
            return "".join(
                p.get("text", "") if isinstance(p, dict) else str(p)
                for p in content
            )
        return str(content) if content else ""

    full_text = ""

    try:
        result    = await asyncio.wait_for(state._agent.ainvoke(agent_input), timeout=90)
        full_text = _extract(result)
    except Exception as e1:
        logger.warning("Primary agent ainvoke failed (%s): %s", type(e1).__name__, e1)

    if not full_text:
        try:
            result    = await asyncio.wait_for(state._fallback_agent.ainvoke(agent_input), timeout=60)
            full_text = _extract(result)
        except Exception as e2:
            logger.warning("Fallback agent ainvoke failed (%s): %s", type(e2).__name__, e2)

    if full_text and full_text.strip().startswith("||SUGGESTIONS||"):
        logger.warning("Agent returned only suggestions block — retrying with bare LLM.")
        full_text = ""

    if not full_text:
        try:
            sys_msg  = _build_system_prompt(
                current_date=datetime.now().strftime("%A, %B %d, %Y"),
                user_role=user_role, user_context=user_context,
                user_profile_context=user_profile_context, avatar_mode=avatar_mode,
            )
            kb_ctx   = ""
            try:
                from core.tools.campus_tools import search_knowledge_base
                kb_ctx = await asyncio.to_thread(search_knowledge_base.invoke, question)
            except Exception:
                pass
            human_content = question
            if kb_ctx:
                human_content = f"{question}\n\n[Knowledge base context:]\n{kb_ctx[:3000]}"
            # Use Groq as the final safety-net LLM (avoids hitting the same
            # OpenRouter free-tier limit that already caused stages 1 & 2 to fail)
            groq_key = os.environ.get("GROQ_API_KEY", "")
            if groq_key:
                direct_llm = ChatGroq(
                    model="llama-3.1-8b-instant",
                    groq_api_key=groq_key,
                    temperature=0.3,
                    max_retries=2,
                )
            else:
                direct_llm = ChatOpenAI(
                    model="openrouter/free",
                    openai_api_key=os.environ.get("OPENROUTER_API_KEY", ""),
                    openai_api_base="https://openrouter.ai/api/v1",
                    temperature=0.3,
                    max_retries=2,
                )
            messages  = [sys_msg] + _flatten_history(chat_history or []) + [HumanMessage(content=human_content)]
            resp      = await direct_llm.ainvoke(messages)
            c         = resp.content
            full_text = ("".join(p.get("text","") if isinstance(p,dict) else str(p) for p in c)
                         if isinstance(c, list) else str(c) if c else "")
        except Exception as e3:
            logger.error("Direct LLM call failed (%s): %s", type(e3).__name__, e3)

    if not full_text:
        full_text = ("I'm sorry, I'm having difficulty right now. "
                     "Please try again in a moment.")

    import re
    parts = re.split(r"(\s+)", full_text)
    for part in parts:
        if part:
            yield part
            await asyncio.sleep(0.005)

    yield f"\x00SOURCES\x00{json.dumps({'sources': [], 'answer': full_text})}\x00END\x00"


def get_reindex_status() -> dict:
    return dict(state._reindex_state)

def trigger_reindex() -> bool:
    if state._reindex_state["status"] == "running":
        return False

    def _run():
        with state._reindex_lock:
            state._reindex_state.update(
                status="running", progress="Deleting old index...",
                error=None, started_at=datetime.utcnow().isoformat(), finished_at=None,
            )
            try:
                if os.path.exists(PERSIST_DB_DIR):
                    shutil.rmtree(PERSIST_DB_DIR)
                state._reindex_state["progress"] = "Loading PDFs..."

                new_vs = Chroma(
                    persist_directory=PERSIST_DB_DIR,
                    embedding_function=state._embeddings,
                    collection_metadata={
                        "hnsw:space":           "cosine",
                        "hnsw:construction_ef": 100,
                        "hnsw:M":               16,
                    },
                )
                new_vs = _build_ingestion(new_vs)
                state._reindex_state["progress"] = "Rebuilding agents..."

                primary_llm  = ChatOpenAI(
                    base_url="https://openrouter.ai/api/v1",
                    api_key=os.getenv("OPENROUTER_API_KEY"),
                    model="meta-llama/llama-3.3-70b-instruct:free",
                    temperature=0.3,
                    max_retries=2,
                )
                fallback_llm = ChatGroq(model="llama-3.1-8b-instant", temperature=0.3)
                state._vectorstore    = new_vs
                state._agent          = create_react_agent(model=primary_llm,  tools=ALL_TOOLS)
                state._fallback_agent = create_react_agent(model=fallback_llm, tools=ALL_TOOLS)
                state._initialized    = True

                state._reindex_state.update(
                    status="done", progress="Re-index complete.",
                    finished_at=datetime.utcnow().isoformat(),
                )
            except Exception as e:
                state._reindex_state.update(
                    status="error", progress="", error=str(e),
                    finished_at=datetime.utcnow().isoformat(),
                )

    threading.Thread(target=_run, daemon=True).start()
    return True

def analyze_conversations(admin_prompt: str, conversation_text: str) -> str:
    if not state._initialized:
        initialize()

    system_content = (
        "You are an expert data analyst reviewing a corpus of student chat conversations "
        "from the TAR UMT (Tunku Abdul Rahman University of Management and Technology) student assistant bot. "
        "Your job is to analyse these conversations and answer the admin's question precisely. "
        "CRITICAL RULES:\n"
        "- Honour the exact count the admin requests (e.g. 'top 6' means exactly 6 items — no more, no less).\n"
        "- Do NOT append suggestions, disclaimers, or filler phrases.\n"
        "- Output clean, structured markdown (numbered lists, bold headers where useful).\n"
        "- Base your analysis ONLY on the conversation data provided; do not hallucinate.\n"
        "- If there is insufficient data to fulfil the request, say so clearly and concisely."
    )

    human_content = (
        f"ADMIN ANALYSIS REQUEST:\n{admin_prompt}\n\n"
        f"--- CONVERSATION DATA ---\n{conversation_text}"
    )

    try:
        llm = ChatOpenAI(
            model="meta-llama/llama-3.3-70b-instruct",
            openai_api_key=os.environ.get("OPENROUTER_API_KEY", ""),
            openai_api_base="https://openrouter.ai/api/v1",
            temperature=0.2,
            max_retries=2,
        )
        messages = [
            SystemMessage(content=system_content),
            HumanMessage(content=human_content),
        ]
        resp = llm.invoke(messages)
        content = resp.content
        if isinstance(content, list):
            return "".join(
                p.get("text", "") if isinstance(p, dict) else str(p)
                for p in content
            )
        return str(content) if content else "No analysis could be generated."
    except Exception as primary_err:
        logger.warning("Primary LLM analyze failed: %s — trying fallback.", primary_err)
        try:
            fallback_llm = ChatOpenAI(
                model="meta-llama/llama-3.1-8b-instruct",
                openai_api_key=os.environ.get("OPENROUTER_API_KEY", ""),
                openai_api_base="https://openrouter.ai/api/v1",
                temperature=0.2,
                max_retries=2,
            )
            messages = [
                SystemMessage(content=system_content),
                HumanMessage(content=human_content),
            ]
            resp = fallback_llm.invoke(messages)
            content = resp.content
            if isinstance(content, list):
                return "".join(
                    p.get("text", "") if isinstance(p, dict) else str(p)
                    for p in content
                )
            return str(content) if content else "No analysis could be generated."
        except Exception as fallback_err:
            logger.error("Fallback LLM analyze also failed: %s", fallback_err)
            return "Analysis failed. Please try again in a moment."
