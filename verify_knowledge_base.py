"""Verify live retrieval separately from answer citations for program pricing, office and interview calls."""

import argparse
import asyncio
from datetime import datetime, timezone
import os
import re
import time
from uuid import uuid4

from dotenv import load_dotenv

from google.genai import errors

from gemini_client import create_gemini_client, embed_text
from knowledge_base import KnowledgeBaseError, knowledge_base_ready, match_passages
from qa_agent import generate_answer
from smoke_test_gemini import error_category


QUESTION = "What does the Standard AI FDE Accelerator plan cost including GST?"
CHECKS = [
    (QUESTION, "Standard (", ("20,060",), 7),
    ("what is the office address of Alumnx AI Labs ?", "Office:",
     ("5th Floor", "CS Coworking Spaces", "Whitefields", "Kondapur", "Hyderabad", "Telangana", "500084"), 3),
    ("Who gets an interview call in the FDE Talent Hunt?", "interview call", ("10",), 16),
]


def check_question(client, question, passage_id, facts, page, scores):
    vector = embed_text(client, f"task: search result | query: {question}")
    passages = match_passages(vector)
    expected = {
        index for index, passage in enumerate(passages, 1)
        if passage_id.casefold() in passage["content"].casefold() and passage["page"] == page
    }
    scores.update(retrieved=bool(expected), cited=False, facts=False)
    if not expected:
        print(f"{passage_id}: retrieval missed the expected passage on page {page}.")
        return False
    print(f"{passage_id}: retrieval passed.")
    answer = generate_answer(client, question, passages)
    citations = set(answer.citations)
    if not expected.intersection(citations) or not citations <= set(range(1, len(passages) + 1)):
        print(f"{passage_id}: citation check failed.")
    else:
        scores["cited"] = True
    normalized = re.sub(r"[,\s]", "", answer.answer.casefold())
    if page == 16 and not re.search(r"\btop\s+(?:10|ten)\b", answer.answer, re.I):
        print("Interview answer did not identify the top ten.")
        return False
    if page != 16 and any(re.sub(r"[,\s]", "", fact.casefold()) not in normalized for fact in facts):
        print(f"{passage_id}: the answer omitted a required fact.")
        return False
    scores["facts"] = True
    if not scores["cited"]:
        return False
    print(f"{passage_id}: answer and p. {page} citation passed.")
    return True


async def confirm_scores(client, pending):
    # Retry only reads while the new runs are being indexed.
    project = client.read_project(project_name=PROJECT)
    for delay in (0, 1, 2, 4, 8):
        if delay:
            await asyncio.sleep(delay)
        for uid in list(pending):
            try:
                run = await client.runs.retrieve(uid, project_id=str(project.id), selects=["ID"])
            except Exception:
                continue
            if str(run.id) == uid:
                print(f"LangSmith confirmed page {pending.pop(uid)}.")
        if not pending:
            return
    raise ValueError("Some benchmark runs could not be verified.")


PROJECT = "alumnx-public-evaluation"


def publish_scores(reports):
    """Only fixed benchmark identifiers and boolean outcomes may leave the verifier."""
    from langsmith import Client

    client = Client(api_key=os.environ["LANGSMITH_API_KEY"], auto_batch_tracing=False)
    try:
        pending = {}
        batch = []
        for page, scores in reports:
            uid = str(uuid4())
            now = datetime.now(timezone.utc)
            batch.append({
                "name": "Overview check", "session_name": PROJECT, "run_type": "chain",
                "id": uid, "trace_id": uid, "dotted_order": now.strftime("%Y%m%dT%H%M%S%fZ") + uid,
                "inputs": {"case": f"overview-page-{page}"},
                "outputs": {key: bool(scores[key]) for key in ("retrieved", "cited", "facts")},
                "start_time": now, "end_time": now,
            })
            pending[uid] = page
        if batch:
            client.multipart_ingest(create=batch)
            asyncio.run(confirm_scores(client, pending))
    finally:
        client.close()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--langsmith", action="store_true", help="Publish only public test IDs and pass/fail metrics.")
    args = parser.parse_args()
    load_dotenv(interpolate=False)
    if args.langsmith and not os.getenv("LANGSMITH_API_KEY", "").strip():
        print("LangSmith key missing. Run without --langsmith for local checks.")
        return 1
    if not knowledge_base_ready():
        print("Knowledge base is not ready. Apply the Supabase migration and activate an index.")
        return 1
    try:
        client = create_gemini_client()
        if client is None:
            print("Gemini credentials are missing.")
            return 1
        with client:
            results = []
            reports = []
            for case in CHECKS:
                scores = {}
                results.append(check_question(client, *case, scores))
                reports.append((case[-1], scores))
                time.sleep(2.2)
            if args.langsmith:
                try:
                    publish_scores(reports)
                except Exception:
                    print("LangSmith publication could not be verified.")
                    return 1
                print("LangSmith confirmed the public benchmark results.")
            return 0 if all(results) else 1
    except errors.APIError as error:
        print(f"Live check failed ({error_category(error)}).")
    except (KnowledgeBaseError, ValueError):
        print("Live check failed (knowledge-base connection or response error).")
    except Exception:
        print("Live check failed (connection or SDK error).")
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
