"""Read-only access to active, reviewed Alumnx passages."""

import json
import os
from pathlib import Path
from typing import TypedDict
from urllib.parse import urlsplit

import httpx
from dotenv import load_dotenv

from gemini_client import EMBEDDING_MODEL


class Passage(TypedDict):
    chunk_id: str
    heading: str
    source: str
    page: int
    version: str
    content: str


class KnowledgeBaseError(RuntimeError):
    pass


def _rpc(function: str, arguments: dict):
    load_dotenv(Path(__file__).with_name(".env"), interpolate=False)
    url = os.getenv("SUPABASE_URL", "").strip().rstrip("/")
    key = os.getenv("SUPABASE_KEY", "").strip()
    target = urlsplit(url)
    if (
        target.scheme != "https"
        or not (target.hostname or "").endswith(".supabase.co")
        or target.username is not None
        or target.path or target.query or target.fragment
        or not key or key == "your_supabase_key"
    ):
        raise KnowledgeBaseError("Supabase configuration is missing or invalid.")

    try:
        response = httpx.post(
            f"{url}/rest/v1/rpc/{function}",
            headers={"apikey": key},
            json=arguments,
            timeout=10,
        )
        response.raise_for_status()
        return response.json()
    except (httpx.HTTPError, ValueError):
        raise KnowledgeBaseError("Supabase knowledge-base request failed.") from None


def knowledge_base_ready() -> bool:
    try:
        return _rpc("alumnx_kb_ready", {"model": EMBEDDING_MODEL}) is True
    except KnowledgeBaseError:
        return False


def match_passages(vector: list[float]) -> list[Passage]:
    return _rpc(
        "alumnx_match_passages",
        {"query_embedding": json.dumps(vector, allow_nan=False), "model": EMBEDDING_MODEL},
    )
