"""Check that the active Supabase version matches the reviewed passages and run public queries."""

from collections import Counter
import json
from pathlib import Path
import time

from dotenv import dotenv_values
from google.genai import errors
import psycopg

from gemini_client import EMBEDDING_MODEL, create_gemini_client, embed_text
from knowledge_base import match_passages
from smoke_test_gemini import error_category


ROOT = Path(__file__).resolve().parent
QUESTIONS = {
    1: ("What is the cover slogan of Alumnx AI Labs?", "Learn AI by building"),
    2: ("What corporate AI training does Alumnx offer?", "Corporate AI training"),
    3: ("Where is the Alumnx office located?", "Office:"),
    4: ("Where did the founder study for his MBA?", "MBA"),
    5: ("What is the Accelerator schedule for Saturday project sessions?", "11 AM to 4 PM"),
    6: ("What is the weekly project in week 4 of the Accelerator curriculum?", "The RAG Chatbot"),
    7: ("Which plan includes placement training and mock interviews?", "Placement training and mock interviews"),
    8: ("Who is eligible for placement support for deserving candidates?", "Placement support"),
    9: ("What does a data scientist focus on?", "Role: Data scientist"),
    10: ("What projects get you noticed by hiring managers?", "Projects that get you noticed"),
    11: ("What should senior leaders and managers focus on?", "Stage: Senior leaders"),
    12: ("How does the WhatsApp agent for the pet vet clinic work?", "Pet owners"),
    13: ("What is the technology behind the research Q&A over hundreds of PDFs?", "Technology: Document ingestion"),
    14: ("Which drone project estimates farm yield?", "solar-powered drone"),
    15: ("What do the alumni success stories have in common?", "What the stories have in common"),
    16: ("Who gets an interview call?", "interview call"),
    17: ("What are the three mandatory deliverables for the Talent Hunt?", "GitHub repository URL"),
}


def verify_database():
    import os

    seed = json.loads((ROOT / "kb_seed.json").read_text(encoding="utf-8"))
    config = dotenv_values(ROOT / ".env", interpolate=False, encoding="utf-8-sig")
    dsn = os.environ.get("SUPABASE_DB_URL") or config.get("SUPABASE_DB_URL")
    if not dsn:
        raise ValueError("A database connection is required for the row audit.")
    with psycopg.connect(dsn, sslmode="require", connect_timeout=10) as db:
        db.execute("set transaction read only")
        rows = db.execute("""
            select c.chunk_id, c.heading, c.page, c.content, c.source,
                exists (
                    select 1 from public.alumnx_match_passages(c.embedding, c.embedding_model) m
                    where m.chunk_id=c.chunk_id and m.version=c.version
                )
            from public.alumnx_kb_chunks c
            join public.alumnx_kb_active a using (version, embedding_model)
            where a.embedding_model = %s
        """, (EMBEDDING_MODEL,)).fetchall()
    expected = {
        (p["chunk_id"], p["heading"], p["page"], p["content"], seed["source"])
        for p in seed["passages"]
    }
    if {row[:5] for row in rows} != expected or not all(row[5] for row in rows):
        raise ValueError("Active row or vector mismatch.")
    print(f"Verified {len(rows)} active passages including source, page and vector self-retrieval.")
    print("Passages by page:", sorted(Counter(row[2] for row in rows).items()))


def main():
    try:
        verify_database()
        misses = []
        with create_gemini_client() as client:
            for page, (question, expected) in QUESTIONS.items():
                if page > 1:
                    time.sleep(2.2)
                vector = embed_text(client, f"task: search result | query: {question}")
                results = match_passages(vector)
                if not any(
                    row["page"] == page and expected.casefold() in row["content"].casefold()
                    for row in results
                ):
                    misses.append(page)
                    print(f"Miss on page {page}. Retrieved IDs:", [row["chunk_id"] for row in results], flush=True)
        print(f"Public question retrieval: {len(QUESTIONS) - len(misses)}/{len(QUESTIONS)}.")
        return int(bool(misses))
    except errors.APIError as error:
        print(f"Live check failed ({error_category(error)}).")
    except Exception as error:
        print("Check failed:", type(error).__name__)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
