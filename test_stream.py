import asyncio
import time
from rag_engine import astream_answer

async def main():
    start = time.perf_counter()
    print("Starting stream...")
    first_token_time = None
    
    import sys
    query = sys.argv[1] if len(sys.argv) > 1 else 'hello'
    async for x in astream_answer(query):
        now = time.perf_counter()
        if first_token_time is None:
            first_token_time = now
            print(f"[{now - start:.2f}s] First token: {repr(x)}")
        else:
            print(f"[{now - start:.2f}s] Token: {repr(x)}")
            
    print(f"[{time.perf_counter() - start:.2f}s] Stream finished.")

asyncio.run(main())
