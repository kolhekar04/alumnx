"""Verify live retrieval separately from answer citations using one public question."""

import re

from google.genai import errors

from gemini_client import create_gemini_client, embed_text
from knowledge_base import KnowledgeBaseError, knowledge_base_ready, match_passages
from qa_agent import generate_answer
from smoke_test_gemini import error_category


QUESTION = "What does the Standard AI FDE Accelerator plan cost including GST?"
EXPECTED_PASSAGE = "plans"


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
            vector = embed_text(client, f"task: search result | query: {QUESTION}")
            passages = match_passages(vector)
            expected_ids = {
                index for index, passage in enumerate(passages, 1)
                if passage["chunk_id"] == EXPECTED_PASSAGE
            }
            if not expected_ids:
                print("Retrieval failed: the pricing passage was not among the top four.")
                return 1
            print("Retrieval passed: the pricing passage was among the top four.")

            answer = generate_answer(client, QUESTION, passages)
            valid_ids = set(range(1, len(passages) + 1))
            citations = set(answer.citations)
            if not expected_ids.intersection(citations) or not citations <= valid_ids:
                print("Answer failed: the pricing passage was not cited correctly.")
                return 1
            if not re.search(r"\b20[,]?060\b", answer.answer):
                print("Answer failed: the response did not contain the documented Standard price.")
                return 1
            print("Answer passed: the documented price and supporting citation were present.")
            return 0
    except errors.APIError as error:
        print(f"Live check failed ({error_category(error)}).")
    except (KnowledgeBaseError, ValueError):
        print("Live check failed (knowledge-base connection or response error).")
    except Exception:
        print("Live check failed (connection or SDK error).")
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
