"""Verify live retrieval separately from answer citations for program pricing, office and interview calls."""

import re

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


def check_question(client, question, passage_id, facts, page):
    vector = embed_text(client, f"task: search result | query: {question}")
    passages = match_passages(vector)
    expected = {
        index for index, passage in enumerate(passages, 1)
        if passage_id.casefold() in passage["content"].casefold() and passage["page"] == page
    }
    if not expected:
        print(f"{passage_id}: retrieval missed the expected passage on page {page}.")
        return False
    print(f"{passage_id}: retrieval passed.")
    answer = generate_answer(client, question, passages)
    citations = set(answer.citations)
    if not expected.intersection(citations) or not citations <= set(range(1, len(passages) + 1)):
        print(f"{passage_id}: citation check failed.")
        return False
    normalized = re.sub(r"[,\s]", "", answer.answer.casefold())
    if page == 16 and not re.search(r"\btop\s+(?:10|ten)\b", answer.answer, re.I):
        print("Interview answer did not identify the top ten.")
        return False
    if page != 16 and any(re.sub(r"[,\s]", "", fact.casefold()) not in normalized for fact in facts):
        print(f"{passage_id}: the answer omitted a required fact.")
        return False
    print(f"{passage_id}: answer and p. {page} citation passed.")
    return True


def main() -> int:
    if not knowledge_base_ready():
        print("Knowledge base is not ready. Apply the Supabase migration and activate an index.")
        return 1
    try:
        client = create_gemini_client()
        if client is None:
            print("Gemini credentials are missing.")
            return 1
        with client:
            results = [check_question(client, *case) for case in CHECKS]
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
