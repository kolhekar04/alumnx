"""Private, per-turn feedback and Gemini usage for the active conversation."""

from contextlib import contextmanager
from contextvars import ContextVar
from functools import lru_cache
from datetime import datetime, timezone
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError
from decimal import Decimal, InvalidOperation
import os
from typing import Literal
from uuid import UUID, uuid4

from pydantic import BaseModel, Field
from vaderSentiment.vaderSentiment import SentimentIntensityAnalyzer


def message_time(message: dict, zone: str | None) -> str:
    """Use the recorded instant, including for older replies with turn metadata."""
    instant = message.get("sent_at") or (message.get("turn") or {}).get("created_at")
    if not instant:
        return message.get("time", "")
    if isinstance(instant, str):
        instant = datetime.fromisoformat(instant)
    if instant.tzinfo is None:
        return message.get("time", "")
    try:
        local = ZoneInfo(zone) if zone else timezone.utc
    except (ZoneInfoNotFoundError, ValueError):
        local = timezone.utc
    label = instant.astimezone(local).strftime("%I:%M %p")
    return f"{label} UTC" if local is timezone.utc else label


Rating = Literal["Happy", "Neutral", "Not happy"]
RATINGS = ("Happy", "Neutral", "Not happy")


class Usage(BaseModel):
    stage: Literal["Query embedding", "Answer", "Resume extraction"]
    model: str
    inputs: int | None = Field(default=None, ge=0)
    outputs: int | None = Field(default=None, ge=0)
    total: int | None = Field(default=None, ge=0)
    characters: int | None = Field(default=None, ge=0)
    query_length: int | None = Field(default=None, ge=0)


class Turn(BaseModel):
    id: UUID = Field(default_factory=uuid4)
    category: Literal["Program Q&A", "Job search", "Resume matching", "Demo chat", "Clarification"]
    rating: Rating | None = None
    created_at: datetime | None = None
    usage: list[Usage] = Field(default_factory=list)


_current: ContextVar[list[Usage] | None] = ContextVar("turn_usage", default=None)


@contextmanager
def measure_turn():
    calls = []
    token = _current.set(calls)
    try:
        yield calls
    finally:
        _current.reset(token)


def record_usage(stage, model, response, *, query_length=None):
    calls = _current.get()
    if calls is None:
        return
    metadata = getattr(response, "usage_metadata", None)
    embedding = getattr(response, "metadata", None)
    outputs = getattr(metadata, "candidates_token_count", None)
    if outputs is not None:
        outputs += getattr(metadata, "thoughts_token_count", None) or 0
    calls.append(Usage(
        stage=stage,
        model=model,
        query_length=query_length,
        inputs=getattr(metadata, "prompt_token_count", None),
        outputs=outputs,
        total=getattr(metadata, "total_token_count", None),
        characters=getattr(embedding, "billable_character_count", None),
    ))


def estimated_inr(call: Usage) -> Decimal | None:
    """Apply configured rates, falling back to text length only for text embeddings."""
    if call.stage == "Query embedding":
        tokens = call.inputs if call.inputs is not None else call.total
        if tokens is not None:
            charge = [("EMBEDDING_INR_PER_MILLION_TOKENS", tokens)]
        else:
            count = call.characters if call.characters is not None else call.query_length
            charge = [("EMBEDDING_INR_PER_MILLION_CHARS", count)]
    else:
        charge = [
            ("GENERATION_INR_PER_MILLION_INPUT", call.inputs),
            ("GENERATION_INR_PER_MILLION_OUTPUT", call.outputs),
        ]
    cost = Decimal(0)
    for key, count in charge:
        if count is None:
            return None
        try:
            rate = Decimal(os.environ.get(key, ""))
        except InvalidOperation:
            return None
        if not rate.is_finite() or rate < 0 or rate > 1_000_000_000:
            return None
        cost += count * rate / 1_000_000
    return cost


@lru_cache(maxsize=1)
def _analyzer():
    return SentimentIntensityAnalyzer()


def conversation_tone(messages: list[dict]) -> str:
    questions = [message["content"] for message in messages if message["role"] == "user"]
    if not questions:
        return "Unrated"
    scores = [_analyzer().polarity_scores(question)["compound"] for question in questions]
    average = sum(scores) / len(scores)
    if average >= 0.05:
        return "Positive"
    if average <= -0.05:
        return "Negative"
    return "Neutral"


def show_insights(messages: list[dict]):
    import streamlit as st

    with st.expander("Chat insights"):
        turns = [Turn.model_validate(message["turn"]) for message in messages if message.get("turn")]
        if not turns:
            st.caption("Send a message to start tracking feedback and usage.")
            return

        st.caption("Your ratings")
        st.write(" · ".join(
            f"{rating}: {sum(turn.rating == rating for turn in turns)}" for rating in RATINGS
        ))
        st.caption("Conversation tone · Local VADER estimate from your messages")
        st.write(conversation_tone(messages))
        rows = []
        total_cost = Decimal(0)
        missing = False
        for index, turn in enumerate(turns, 1):
            cost = Decimal(0)
            complete = True
            for call in turn.usage:
                estimate = estimated_inr(call)
                if estimate is None:
                    complete = False
                else:
                    cost += estimate
                rows.append({
                    "Query": index, "Stage": call.stage, "Model": call.model,
                    "Input": call.inputs, "Output incl. thinking": call.outputs,
                    "Total tokens": call.total, "Billable characters": call.characters,
                    "Est. INR": float(estimate) if estimate is not None else None,
                })
            missing |= not complete
            total_cost += cost
            label = f"₹{cost:.6f}" if complete else "Cost unavailable"
            st.caption(f"Q{index} · {turn.category} · {turn.rating or 'Unrated'} · {label}")
        if missing:
            st.caption(f"Conversation cost unavailable. Known subtotal: ?{total_cost:.6f}. Missing rates or counts prevent a complete estimate.")
        else:
            st.caption(f"Estimated Gemini cost for this chat: ₹{total_cost:.6f}")
        if rows:
            st.dataframe(rows, hide_index=True)
            st.caption("Provider usage · Open the table full screen for stage details. Blank values are unreported.")
        else:
            st.caption("No Gemini usage recorded.")
