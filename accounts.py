"""Supabase email authentication and user-scoped chat snapshots."""

from datetime import datetime
import os
from pathlib import Path
from urllib.parse import urlsplit
from uuid import UUID

from chat_insights import Turn

import httpx
from dotenv import load_dotenv
from pydantic import AwareDatetime, BaseModel, Field, ValidationError, field_validator
from typing import Literal


class AccountError(Exception):
    """Safe, user-facing failure."""


class RateLimited(AccountError):
    def __init__(self, response: httpx.Response):
        delay = response.headers.get("retry-after", "").strip()
        self.seconds = int(delay) if delay.isascii() and delay.isdigit() and 0 < len(delay) <= 8 else 0
        if self.seconds:
            guidance = f"Try again in {self.seconds} seconds."
        else:
            guidance = "Please wait before trying again."
        if auth_code(response) == "over_email_send_rate_limit":
            reason = "Email sending limit reached. Check your inbox and spam folder first."
            if not self.seconds:
                guidance = "If the project quota is exhausted, wait an hour before retrying."
        else:
            reason = "Too many requests."
        super().__init__(f"{reason} {guidance}")


def auth_code(response: httpx.Response) -> str:
    try:
        data = response.json()
    except ValueError:
        return ""
    if isinstance(data, dict):
        return data.get("code") or data.get("error_code") or ""
    return ""


class Citation(BaseModel):
    heading: str
    source: str
    page: int
    version: str


class Opening(BaseModel):
    title: str
    details: str
    url: str
    reason: str = ""

    @field_validator("url")
    @classmethod
    def valid_link(cls, url: str) -> str:
        target = urlsplit(url)
        if (
            target.scheme != "https" or target.username is not None
            or target.hostname not in {"alumnx.com", "www.alumnx.com", "jobs.alumnx.com"}
            or any(char.isspace() for char in url)
        ):
            raise ValueError("Invalid job link")
        return url


class Message(BaseModel):
    role: Literal["user", "assistant"]
    content: str
    sources: list[Citation] = Field(default_factory=list)
    jobs: list[Opening] = Field(default_factory=list)
    kb_topic: bool = False
    turn: Turn | None = None
    job_keyword: str | None = Field(default=None, max_length=80)
    sent_at: AwareDatetime | None = None
    time: str = Field(default="", pattern=r"^(?:\d{2}:\d{2} [AP]M)?$")


def snapshot(messages: list[dict]) -> list[dict]:
    try:
        return [Message.model_validate(message).model_dump(mode="json", exclude_none=True) for message in messages]
    except (ValidationError, TypeError):
        raise AccountError("This conversation contains unsupported data.") from None


def request(method, route, *, token=None, body=None, params=None):
    load_dotenv(Path(__file__).with_name(".env"), interpolate=False)
    url = os.getenv("SUPABASE_URL", "").strip().rstrip("/")
    key = os.getenv("SUPABASE_KEY", "").strip()
    target = urlsplit(url)
    if (
        target.scheme != "https" or not (target.hostname or "").endswith(".supabase.co")
        or target.netloc != target.hostname or target.path or target.query or target.fragment
        or not key or key.startswith(("sb_secret_", "your_"))
    ):
        raise AccountError("Check the Supabase URL and publishable key.")
    headers = {"apikey": key}
    if method == "PATCH":
        headers["Prefer"] = "return=representation"
    if token:
        headers["Authorization"] = f"Bearer {token}"
    try:
        response = httpx.request(
            method, url + route, headers=headers, json=body, params=params, timeout=12
        )
        if response.status_code == 429:
            raise RateLimited(response)
        if response.status_code in (401, 403) and token:
            raise AccountError("Your session expired. Sign out and sign in again.")
        if response.is_error and route == "/auth/v1/signup":
            if auth_code(response) == "email_address_not_authorized":
                raise AccountError("The email provider restricts this address. Ask the app owner to configure custom SMTP.")
        if response.is_error and route.startswith("/auth/"):
            raise AccountError("Check your email, password and email confirmation, then try again.")
        response.raise_for_status()
        return response.json() if response.content else None
    except (httpx.HTTPError, ValueError):
        raise AccountError("Supabase is unavailable. Please try again.") from None


def authenticate(email: str, password: str, *, register: bool) -> str | None:
    if not email.strip() or not password:
        raise AccountError("Enter your email and password.")
    result = request(
        "POST", "/auth/v1/signup" if register else "/auth/v1/token",
        params=None if register else {"grant_type": "password"},
        body={"email": email.strip(), "password": password},
    )
    token = result.get("access_token")
    if not token and not register:
        raise AccountError("Sign-in failed. Please try again.")
    return token


CHATS = "/rest/v1/alumnx_saved_chats"


def save_chat(token: str, messages: list[dict]):
    if not messages or len(messages) > 500:
        raise AccountError("Save a conversation with 1 to 500 messages.")
    request("POST", CHATS, token=token, body={"messages": snapshot(messages)})


def rename_chat(token: str, chat_id: str, title: str):
    title = title.strip()
    if not 1 <= len(title) <= 80:
        raise AccountError("Enter a chat name of 1 to 80 characters.")
    updated = request("PATCH", CHATS, token=token, body={"title": title},
                      params={"id": f"eq.{UUID(chat_id)}", "select": "id"})
    if not updated:
        raise AccountError("This saved conversation is unavailable.")


def list_chats(token: str) -> dict[str, dict]:
    rows = request("GET", CHATS, token=token, params={
        "select": "id,title,saved_at,started:messages->0->>sent_at,opening:messages->0->>content", "order": "saved_at.desc", "limit": 50,
    })
    return {row["id"]: row for row in rows}


def dashboard_chats(token: str) -> list[tuple[str, list[dict]]]:
    """Read only the caller's latest copies through the RLS-protected endpoint."""
    rows = request("GET", CHATS, token=token, params={
        "select": "saved_at,messages", "order": "saved_at.desc,id.desc", "limit": 50,
    })
    chats = []
    for index, row in enumerate(rows, 1):
        timestamp = datetime.fromisoformat(row["saved_at"]).strftime("%d %b %Y, %H:%M:%S UTC")
        chats.append((f"{index}. {timestamp}", snapshot(row["messages"])))
    return chats


def load_chat(token: str, chat_id: str) -> list[dict]:
    rows = request("GET", CHATS, token=token, params={
        "select": "messages", "id": f"eq.{UUID(chat_id)}",
    })
    if not rows:
        raise AccountError("This saved conversation is unavailable.")
    return snapshot(rows[0]["messages"])


def delete_chat(token: str, chat_id: str):
    request("DELETE", CHATS, token=token, params={"id": f"eq.{UUID(chat_id)}"})


def sign_out(token: str):
    request("POST", "/auth/v1/logout", token=token, params={"scope": "local"})
