import os
import asyncio
from dotenv import load_dotenv
from langchain_openai import ChatOpenAI
from langchain_groq import ChatGroq
from langchain_core.messages import HumanMessage

load_dotenv(override=True)

async def test_llm():
    try:
        direct_llm = ChatOpenAI(
            model="openrouter/free",
            openai_api_key=os.environ.get("OPENROUTER_API_KEY", ""),
            openai_api_base="https://openrouter.ai/api/v1",
            temperature=0.3,
            max_retries=2,
        )
        print("Testing direct_llm ainvoke...")
        resp = await direct_llm.ainvoke([HumanMessage(content="Hello")])
        print("OpenRouter Success:", resp.content)
    except Exception as e:
        print("Failed OpenRouter:", type(e).__name__, str(e))
        
    try:
        groq_llm = ChatGroq(
            model="llama-3.1-8b-instant",
            groq_api_key=os.environ.get("GROQ_API_KEY", ""),
            temperature=0.3,
            max_retries=2,
        )
        print("Testing groq_llm ainvoke...")
        resp = await groq_llm.ainvoke([HumanMessage(content="Hello")])
        print("Groq Success:", resp.content)
    except Exception as e:
        print("Failed Groq:", type(e).__name__, str(e))

asyncio.run(test_llm())

