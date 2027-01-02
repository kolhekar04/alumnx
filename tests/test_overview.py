"""Regression coverage for all pages of the program overview."""

from collections import Counter
import json
from pathlib import Path
import re
from unittest.mock import Mock

from import_overview import CONTROLS, LAYOUT, LOCAL, build_seed, pack, table_rows
from index_knowledge_base import EMBEDDING_DIMENSION, build_seed_sql
import pytest

ROOT = Path(__file__).resolve().parents[1]
SEED = json.loads((ROOT / "kb_seed.json").read_text(encoding="utf-8"))
PASSAGES = SEED["passages"]


def text_for(page):
    return "\n".join(row["content"] for row in PASSAGES if row["page"] == page)


def test_each_page_is_represented_and_has_valid_passages():
    assert {row["page"] for row in PASSAGES} == set(range(1, 18))
    assert len({row["chunk_id"] for row in PASSAGES}) == len(PASSAGES)
    for row in PASSAGES:
        assert row["heading"].strip()
        assert 0 < len(row["content"].encode("utf-8")) <= 400
        assert not CONTROLS.search(row["heading"] + " " + row["content"])


def test_talent_hunt_rank_and_step_agree_and_results_continue_on_next_page():
    page = text_for(16)
    assert "Rank: Top 10 | What you get: Interview calls." in page
    assert "Interview calls | What happens: The top 10 get an interview call." in page
    assert "Step: 6. Results" in text_for(17)
    assert "Every participant gets a certificate" in text_for(17)


def test_weekly_projects_and_topics_keep_the_week_number():
    week_rows = [row["content"] for row in PASSAGES if row["page"] == 6]
    for week in range(1, 7):
        matching = [text for text in week_rows if text.startswith(f"Week: Week {week} |")]
        assert any("Theme and dates:" in text for text in matching)
        assert any("Weekly project" in text for text in matching)


def test_table_columns_survive_packing():
    rows = table_rows([["Tier", "Reward"], ["Rank 1", "Internship"], ["Top 10", "Interview"]], None)
    assert list(pack(rows)) == ["Tier: Rank 1 | Reward: Internship\nTier: Top 10 | Reward: Interview"]


def test_reindex_reuses_vectors_only_for_identical_embedding_inputs(tmp_path):
    client = Mock()
    seed = dict(SEED, passages=[dict(PASSAGES[0])])
    with pytest.MonkeyPatch.context() as patch:
        embed = Mock(return_value=[0.1] * EMBEDDING_DIMENSION)
        patch.setattr("index_knowledge_base.embed_text", embed)
        first = build_seed_sql(client, seed, tmp_path)
        assert first == build_seed_sql(client, seed, tmp_path)
        assert embed.call_count == 1
        seed["passages"][0]["heading"] += " changed"
        assert build_seed_sql(client, seed, tmp_path) != first
        assert embed.call_count == 2


@pytest.mark.skipif(not LOCAL.is_file(), reason="Local PDF extraction required for reconstruction check.")
def test_reviewed_seed_can_be_rebuilt_from_local_rows():
    pages = json.loads(LOCAL.read_text(encoding="utf-8"))["pages"]
    assert build_seed(pages) == SEED
    for number, blocks in enumerate(pages, 1):
        rows = Counter(block["table"] for block in blocks if "table" in block)
        assert list(rows.values()) == LAYOUT[number - 1]

def test_private_search_keeps_the_row_and_reads_wrapped_lines_locally(tmp_path, monkeypatch):
    import hashlib
    from source_search import original_pages, search_rows

    pages = [[{"text": "A fictional name", "size": 12}, {"text": "continued words", "size": 11},
              {"table": 1, "cells": ["Rank 10", "Interview calls"]}]]
    archive = tmp_path / "archive.json"
    archive.write_text(json.dumps({"sha256": hashlib.sha256(b"fixture").hexdigest(), "pages": pages}))
    monkeypatch.setattr("source_search.ARCHIVE", archive)
    assert original_pages(b"wrong edition") is None
    assert original_pages(b"fixture") == pages
    assert list(search_rows(pages, "name continued")) == [(1, "A fictional name continued words")]
    assert list(search_rows(pages, "interview calls")) == [(1, "Rank 10 | Interview calls")]
    assert list(search_rows(pages, page_number=2)) == []


def test_all_table_cells_in_local_archive_are_searchable():
    if not LOCAL.is_file():
        pytest.skip("Full local extraction is only on the document owner's machine.")
    from source_search import search_rows

    pages = json.loads(LOCAL.read_text(encoding="utf-8"))["pages"]
    rows = [block for page in pages for block in page if "cells" in block]
    assert sum(len(row["cells"]) for row in rows) == 211
    for number, blocks in enumerate(pages, 1):
        original = "\n".join(block.get("text") or " | ".join(block["cells"]) for block in blocks)
        searchable = "\n".join(row for _, row in search_rows(pages, page_number=number))
        assert " ".join(original.split()) == " ".join(searchable.split())


def test_local_reader_in_streamlit_does_not_call_gemini(tmp_path, monkeypatch):
    from streamlit.testing.v1 import AppTest
    from unittest.mock import patch
    import hashlib

    pdf_bytes = b"fictional local source"
    archive = tmp_path / "overview.json"
    archive.write_text(json.dumps({
        "sha256": hashlib.sha256(pdf_bytes).hexdigest(),
        "pages": [[] for _ in range(15)] + [[
            {"cells": ["5. Interview calls", "The top 10 get an interview call."], "table": 1}
        ], []],
    }), encoding="utf-8")
    monkeypatch.setattr("source_search.ARCHIVE", archive)
    with patch("gemini_client.create_gemini_client") as model:
        app = AppTest.from_file(str(ROOT / "app.py"), default_timeout=25).run()
        next(item for item in app.toggle if item.label == "Search PDF locally").set_value(True).run()
        assert any("Enable program Q&A" in note.value and "Gemini" in note.value for note in app.sidebar.caption)
        app.file_uploader[1].set_value(("overview.pdf", pdf_bytes, "application/pdf")).run()
        assert not app.exception
        next(item for item in app.text_input if item.label == "Find an exact phrase").set_value("Interview calls").run()
        assert not app.exception
        assert any("The top 10 get an interview call" in line.value for line in app.sidebar.text)
        model.assert_not_called()
