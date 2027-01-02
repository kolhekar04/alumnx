"""Shared SDK configuration for the Alumnx Gemini proxy."""

import os
from pathlib import Path

from dotenv import load_dotenv
from chat_insights import record_usage
from google import genai
from google.genai import types


KEY_ENV_VAR = "GEMINI_FDE_TALENT_HUNT_KEY"
KEY_PLACEHOLDER = "your_gemini_fde_talent_hunt_key"
PROXY_BASE_URL = "https://fde-talent-hunt-geminikeys.onrender.com"
DEFAULT_GENERATION_MODEL = "gemini-3.1-flash-lite"
EMBEDDING_MODEL = "gemini-embedding-2"
EMBEDDING_DIMENSION = 768


def create_gemini_client() -> genai.Client | None:
    """Return a proxy client when a key is configured."""
    load_dotenv(Path(__file__).with_name(".env"), interpolate=False)
    api_key = os.getenv(KEY_ENV_VAR, "").strip()
    if not api_key or api_key == KEY_PLACEHOLDER:
        return None

    return genai.Client(
        api_key=api_key,
        vertexai=False,
        http_options={
            "base_url": PROXY_BASE_URL,
            "timeout": 30_000,
            "retry_options": {"attempts": 1},
        },
    )


def embed_text(client: genai.Client, text: str) -> list[float]:
    """Embed one non-sensitive passage or search query at the shared dimension."""
    result = client.models.embed_content(
        model=EMBEDDING_MODEL,
        contents=text,
        config=types.EmbedContentConfig(output_dimensionality=EMBEDDING_DIMENSION),
    )
    record_usage("Query embedding", EMBEDDING_MODEL, result, query_length=len(text))
    embeddings = result.embeddings or []
    if len(embeddings) != 1:
        raise ValueError("Gemini did not return exactly one embedding.")
    values = embeddings[0].values or []
    if len(values) != EMBEDDING_DIMENSION:
        raise ValueError("Gemini returned an unexpected embedding dimension.")
    return values
