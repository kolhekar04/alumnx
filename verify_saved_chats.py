"""Check a fictional saved reply as two Supabase identities, rolling back every write."""

import json
import os
from pathlib import Path
from urllib.parse import urlsplit
from uuid import uuid4

from dotenv import load_dotenv
import psycopg
from psycopg.types.json import Jsonb

from accounts import snapshot
from chat_insights import RATINGS, Turn, Usage


def verify(db):
    owner, other = uuid4(), uuid4()
    turn = Turn(
        category="Program Q&A", rating=RATINGS[0],
        usage=[Usage(stage="Answer", model="fictional", inputs=12, outputs=9, total=21)],
    )
    messages = snapshot([
        {"role": "user", "content": "A public demo question"},
        {"role": "assistant", "content": "A fictional answer", "turn": turn.model_dump(mode="json")},
    ])

    def assume(user):
        claims = json.dumps({"sub": str(user), "role": "authenticated"})
        db.execute("select set_config('request.jwt.claims', %s, true)", (claims,))
        if db.execute("select auth.uid()").fetchone()[0] != user:
            raise ValueError("Unexpected test identity.")

    with db.transaction(force_rollback=True):
        db.execute("insert into auth.users (id) values (%s), (%s)", (owner, other))
        db.execute("set local role authenticated")
        assume(owner)
        chat_id = db.execute(
            "insert into public.alumnx_saved_chats(messages) values (%s) returning id", (Jsonb(messages),)
        ).fetchone()[0]
        read = "select messages from public.alumnx_saved_chats where id=%s"
        remove = "delete from public.alumnx_saved_chats where id=%s"
        assume(other)
        if db.execute(read, (chat_id,)).fetchone() or db.execute(remove, (chat_id,)).rowcount:
            raise ValueError("Unexpected cross-account access.")
        assume(owner)
        restored = snapshot(db.execute(read, (chat_id,)).fetchone()[0])
        if restored != messages or Turn.model_validate(restored[-1]["turn"]) != turn:
            raise ValueError("The rating or usage changed on reopen.")
        if db.execute(remove, (chat_id,)).rowcount != 1:
            raise ValueError("Owner could not delete the test row.")
    if db.execute("select count(*) from auth.users where id in (%s,%s)", (owner, other)).fetchone()[0]:
        raise ValueError("Test identities remained after rollback.")


def main():
    load_dotenv(Path(__file__).with_name(".env"), interpolate=False, encoding="utf-8-sig")
    dsn = os.getenv("SUPABASE_DB_URL", "")
    try:
        target = urlsplit(dsn)
        project = urlsplit(os.environ["SUPABASE_URL"]).hostname.split(".")[0]
        if not (target.hostname == f"db.{project}.supabase.co" or (
            (target.hostname or "").endswith(".pooler.supabase.com")
            and target.username == f"postgres.{project}"
        )):
            print("Check the project and database connection settings.")
            return 1
        with psycopg.connect(dsn, sslmode="require", connect_timeout=10, autocommit=True) as db:
            verify(db)
        print("Private snapshot, rating, usage and isolation verified. Test identities rolled back.")
        return 0
    except Exception as error:
        print("Saved-chat check failed:", type(error).__name__)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
