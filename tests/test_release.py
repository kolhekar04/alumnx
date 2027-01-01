from unittest.mock import AsyncMock
"""Credential-free acceptance tests using fictional examples only."""

import json
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

import pytest
from streamlit.testing.v1 import AppTest

import qa_agent
from resume_match import Profile, rank_jobs
import verify_knowledge_base as checks


ROOT = Path(__file__).resolve().parents[1]
EXAMPLES = json.loads((ROOT / "tests/fixtures/fictional_jobs.json").read_text(encoding="utf-8"))


@pytest.mark.parametrize("example", EXAMPLES)
def test_saved_examples_have_repeatable_rank_and_original_links(example):
    ranked = rank_jobs(Profile.model_validate(example["profile"]), example["jobs"])
    assert [item["url"] for item in ranked] == [example["jobs"][i]["url"] for i in example["expected"]]
    assert all(item["reason"] for item in ranked)


def test_review_distinguishes_retrieval_from_incorrect_answer_and_citation():
    case = ("What is the listed fee?", "Standard plan", ("123",), 7)
    scores = {}
    passages = [{"content": "Standard plan: 123", "page": 7}, {"content": "Something else", "page": 2}]
    with patch.object(checks, "embed_text", return_value=[1]), patch.object(
        checks, "match_passages", return_value=passages
    ), patch.object(checks, "generate_answer") as generate:
        generate.return_value = SimpleNamespace(answer="123", citations=[2])
        assert not checks.check_question(None, *case, scores)
        assert scores == {"retrieved": True, "cited": False, "facts": True}
        generate.return_value = SimpleNamespace(answer="999", citations=[1])
        assert not checks.check_question(None, *case, scores)
        assert scores == {"retrieved": True, "cited": True, "facts": False}


def test_langsmith_export_is_restricted_to_metrics(monkeypatch):
    monkeypatch.setenv("LANGSMITH_API_KEY", "fixture")
    with patch("langsmith.Client") as sdk:
        service = sdk.return_value
        service.runs.retrieve = AsyncMock(side_effect=lambda uid, **kw: SimpleNamespace(id=uid))
        checks.publish_scores([(7, {"retrieved": True, "cited": True, "facts": False, "question": "private"})])
        kwargs = service.multipart_ingest.call_args.kwargs["create"][0]
        assert kwargs["trace_id"] == kwargs["id"] and kwargs["dotted_order"].endswith(kwargs["id"])
        assert kwargs["inputs"] == {"case": "overview-page-7"}
        assert kwargs["outputs"] == {"retrieved": True, "cited": True, "facts": False}
        assert "private" not in str(kwargs)
        service.close.assert_called_once()


def test_missing_context_and_unrelated_claims_do_not_get_invented_sources():
    embed = Mock(return_value=[0.1])
    generate = Mock(return_value=qa_agent.GroundedAnswer(answer="", citations=[]))
    graph = qa_agent.build_graph(embed, Mock(return_value=[{"content": "Demo text"}]), generate)
    result = graph.invoke({"question": "What about the fee?"})
    assert result["reply"].endswith("?")
    embed.assert_not_called()
    unsupported = graph.invoke({"question": "Is there a space station on the moon?"})
    assert unsupported["reply"] == qa_agent.NOT_FOUND and not unsupported["sources"]


def test_hosted_gate_requires_auth_before_showing_paid_tools(monkeypatch):
    monkeypatch.setenv("ALUMNX_REQUIRE_SIGN_IN", "true")
    with patch("knowledge_base.knowledge_base_ready") as ready, patch(
        "accounts.list_chats", return_value={}
    ):
        app = AppTest.from_file(str(ROOT / "app.py"), default_timeout=25).run()
        assert not app.exception
        assert not app.chat_input and not app.file_uploader
        assert len(app.text_input) == 2
        ready.assert_not_called()
        app.session_state.account_token = "demo"
        app.run()
        assert app.chat_input and not app.exception
        next(button for button in app.button if button.label == "Sign out").click()
        with patch("accounts.sign_out"):
            app.run()
        assert not app.chat_input and not app.exception


def test_delayed_read_does_not_block_later_benchmarks_or_duplicate_writes(monkeypatch):
    monkeypatch.setenv("LANGSMITH_API_KEY", "fixture")
    with patch("langsmith.Client") as sdk, patch.object(checks.asyncio, "sleep"):
        service = sdk.return_value
        seen = set()

        def read(uid, *, project_id, selects):
            assert selects == ["ID"]
            assert len(service.multipart_ingest.call_args.kwargs["create"]) == 3
            assert service.multipart_ingest.call_count == 1
            if uid not in seen:
                seen.add(uid)
                raise LookupError("Pending indexing")
            return SimpleNamespace(id=uid)

        service.runs.retrieve = AsyncMock(side_effect=read)
        checks.publish_scores([(page, dict(retrieved=True, cited=True, facts=True)) for page in (7, 3, 16)])
        assert service.multipart_ingest.call_count == 1
        assert service.runs.retrieve.await_count == 6
