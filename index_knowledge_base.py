"""Embed the reviewed public seed and update the Supabase index atomically."""

import argparse
from hashlib import sha256
import json
from math import isfinite
import os
from pathlib import Path
import time
from urllib.parse import urlsplit

from dotenv import load_dotenv
from google.genai import errors

from gemini_client import EMBEDDING_DIMENSION, EMBEDDING_MODEL, create_gemini_client, embed_text
from smoke_test_gemini import error_category


ROOT = Path(__file__).resolve().parent
OUTPUT = ROOT / ".alumnx" / "load_knowledge_base.sql"


def quote(value: str) -> str:
    return "'" + value.replace("'", "''") + "'"


def build_seed_sql(client, seed: dict, cache: Path | None = None) -> str:
    fingerprint = sha256(
        json.dumps([EMBEDDING_MODEL, seed], sort_keys=True, ensure_ascii=False).encode("utf-8")
    ).hexdigest()[:12]
    version = f"{seed['version']}-{fingerprint}"
    rows = []
    previous_call = None
    for passage in seed["passages"]:
        heading = passage["heading"]
        content = passage["content"]
        if len(content.encode("utf-8")) > 400:
            raise ValueError("A reviewed passage exceeds the preview size limit.")
        text = f"title: {heading} | text: {content}"
        digest = sha256(f"{EMBEDDING_MODEL}|{EMBEDDING_DIMENSION}|{text}".encode()).hexdigest()
        cached = cache / f"{digest}.json" if cache else None
        if cached and cached.is_file():
            values = json.loads(cached.read_text(encoding="utf-8"))
        else:
            if previous_call is not None:
                time.sleep(max(0, 2.2 - (time.monotonic() - previous_call)))
            previous_call = time.monotonic()
            values = embed_text(client, text)
        if len(values) != EMBEDDING_DIMENSION or not all(isfinite(value) for value in values):
            raise ValueError("Invalid embedding values.")
        if cached and not cached.exists():
            cached.parent.mkdir(parents=True, exist_ok=True)
            temp = cached.with_suffix(".tmp")
            temp.write_text(json.dumps(values), encoding="utf-8")
            temp.replace(cached)
        fields = [version, passage["chunk_id"], EMBEDDING_MODEL, heading, seed["source"]]
        fields = [quote(field) for field in fields]
        fields.extend([str(int(passage["page"])), quote(content), quote(json.dumps(values))])
        rows.append("(" + ", ".join(fields) + ")")

    if not rows:
        raise ValueError("At least one reviewed passage is needed.")
    joined = ",\n".join(rows)
    return f"""begin;
set local standard_conforming_strings = on;
insert into public.alumnx_kb_chunks
(version, chunk_id, embedding_model, heading, source, page, content, embedding)
values
{joined}
on conflict (version, chunk_id) do nothing;
insert into public.alumnx_kb_active (singleton, version, embedding_model)
values (true, {quote(version)}, {quote(EMBEDDING_MODEL)})
on conflict (singleton) do update
set version = excluded.version, embedding_model = excluded.embedding_model;
commit;
"""


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--apply", action="store_true", help="Generate and apply SQL via SUPABASE_DB_URL.")
    modes.add_argument("--apply-existing", action="store_true", help="Apply the last generated SQL without model calls.")
    args = parser.parse_args()
    load_dotenv(ROOT / ".env", interpolate=False)
    dsn = os.getenv("SUPABASE_DB_URL", "").strip()
    if args.apply or args.apply_existing:
        try:
            uri = urlsplit(dsn)
            host = uri.hostname or ""
            valid_host = host.endswith(".pooler.supabase.com") or (
                host.startswith("db.") and host.endswith(".supabase.co")
            )
            valid_uri = (
                uri.scheme in {"postgres", "postgresql"}
                and valid_host
                and uri.port == 5432
                and bool(uri.password)
                and not uri.fragment
                and "[YOUR-PASSWORD]" not in dsn
            )
        except ValueError:
            valid_uri = False
        if not valid_uri:
            print("Set a Supabase Session pooler or direct Postgres URI in SUPABASE_DB_URL.")
            return 1

    try:
        if not args.apply_existing:
            client = create_gemini_client()
            if client is None:
                print("Set GEMINI_FDE_TALENT_HUNT_KEY before indexing.")
                return 1
            seed = json.loads((ROOT / "kb_seed.json").read_text(encoding="utf-8"))
            with client:
                sql = build_seed_sql(client, seed, OUTPUT.parent / "vectors")
            OUTPUT.parent.mkdir(exist_ok=True)
            temporary = OUTPUT.with_suffix(".tmp")
            temporary.write_text(sql, encoding="utf-8")
            temporary.replace(OUTPUT)
            print(f"Prepared {len(seed['passages'])} reviewed passages in .alumnx/load_knowledge_base.sql.")

        if args.apply or args.apply_existing:
            import psycopg

            with psycopg.connect(dsn, sslmode="require", connect_timeout=10, autocommit=True) as db:
                db.execute((ROOT / "supabase/001_knowledge_base.sql").read_text(encoding="utf-8"))
                db.execute(OUTPUT.read_text(encoding="utf-8"))
            print("Supabase migration applied and the new knowledge-base version activated.")
        return 0
    except errors.APIError as error:
        print(f"Indexing failed ({error_category(error)}).")
    except Exception as error:
        category = getattr(error, "sqlstate", None) or type(error).__name__
        print(f"Knowledge-base setup failed ({category}).")
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
