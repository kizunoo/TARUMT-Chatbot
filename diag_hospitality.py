"""
Diagnostic script: check what the vector store actually returns for
hospitality-related queries, and whether the FSSH PDF content is indexed.
"""
import sys
sys.path.insert(0, r"c:\Projects\tarumt_bot")

import rag_engine

rag_engine.initialize()

vs = rag_engine._vectorstore

queries = [
    "Bachelor of Hospitality Management",
    "hospitality management fees",
    "FSSH hospitality bachelor",
    "fees for bachelor of hospitality management TAR UMT",
]

print("\n" + "="*70)
print("RAW SIMILARITY SCORES (no threshold applied)")
print("="*70)
for q in queries:
    print(f"\n>>> Query: {q!r}")
    results = vs.similarity_search_with_relevance_scores(q, k=6)
    for doc, score in results:
        src = doc.metadata.get("source", "?")
        import os
        src = os.path.basename(src)
        snippet = doc.page_content[:120].replace("\n", " ").strip()
        print(f"  [{score:.4f}] {src}: {snippet!r}")

print("\n" + "="*70)
print("FSSH PDF CHUNKS — keyword scan")
print("="*70)
all_data = vs.get()
hospitality_chunks = [
    (meta.get("source","?"), content[:200])
    for content, meta in zip(all_data["documents"], all_data["metadatas"])
    if "hospitality" in content.lower()
]
print(f"Found {len(hospitality_chunks)} chunks mentioning 'hospitality'")
for src, content in hospitality_chunks[:10]:
    import os
    print(f"\n  [{os.path.basename(src)}]\n  {content!r}")
