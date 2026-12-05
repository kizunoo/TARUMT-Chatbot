import asyncio
from rag_engine import astream_answer
import time

async def main():
    chat_history = [
        ("what are the events nowadays", "There are various events happening on campus, including the Annual Career Fair 2026, which will take place this Friday at the Main Hall.")
    ]
    query = "this friday? as in 10 july?"
    
    print("Testing follow-up...")
    async for chunk in astream_answer(query, chat_history):
        # ignore sentinel
        if chunk.startswith("\x00SOURCES"):
            continue
        print(chunk, end="", flush=True)
    print("\nDone.")

asyncio.run(main())
