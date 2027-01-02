from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import patch

from streamlit.testing.v1 import AppTest

from accounts import snapshot
from chat_insights import (
    Turn, Usage, conversation_tone, estimated_inr, measure_turn, record_usage,
)


def test_reported_usage_is_scoped_to_the_turn_and_missing_counts_stay_unknown():
    response = SimpleNamespace(usage_metadata=SimpleNamespace(
        prompt_token_count=150, candidates_token_count=20, thoughts_token_count=5, total_token_count=175,
    ))
    with measure_turn() as first:
        record_usage("Answer", "public-test", response)
        with measure_turn() as second:
            record_usage("Query embedding", "embedding-test", SimpleNamespace(metadata=None))
        record_usage("Resume extraction", "public-test", response)
    record_usage("Answer", "public-test", response)
    assert [call.stage for call in first] == ["Answer", "Resume extraction"]
    assert first[0].outputs == 25 and first[0].total == 175
    assert second[0].characters is None and second[0].total is None
    assert estimated_inr(second[0]) is None


def test_optional_rates_require_complete_valid_inputs(monkeypatch):
    call = Usage(stage="Answer", model="test", inputs=100, outputs=25)
    monkeypatch.setenv("GENERATION_INR_PER_MILLION_INPUT", "10")
    monkeypatch.setenv("GENERATION_INR_PER_MILLION_OUTPUT", "20")
    assert estimated_inr(call) == Decimal("0.0015")
    embedding = Usage(stage="Query embedding", model="test", characters=50)
    monkeypatch.setenv("EMBEDDING_INR_PER_MILLION_CHARS", "2")
    assert estimated_inr(embedding) == Decimal("0.0001")
    for invalid in ("", "-1", "NaN", "no rate"):
        monkeypatch.setenv("GENERATION_INR_PER_MILLION_OUTPUT", invalid)
        assert estimated_inr(call) is None


def test_tone_uses_only_user_text_without_human_ratings():
    messages = [
        {"role": "user", "content": "This is great, thank you!"},
        {"role": "assistant", "content": "Terrible disaster!", "turn": {"rating": "Not happy"}},
    ]
    assert conversation_tone(messages) == "Positive"
    assert conversation_tone([]) == "Unrated"


def test_snapshot_round_trip_preserves_feedback_and_stage_metadata():
    turn = Turn(category="Program Q&A", rating="Neutral", usage=[
        Usage(stage="Answer", model="test", total=57),
    ])
    messages = [{"role": "assistant", "content": "A public reply", "turn": turn.model_dump(mode="json")}]
    saved = snapshot(messages)
    assert Turn.model_validate(saved[0]["turn"]) == turn


def test_user_can_change_rating_and_clear_insights():
    app = AppTest.from_file("../app.py", default_timeout=20).run()
    app.chat_input[0].set_value("Demo chat").run()
    assert not app.exception
    app.get("pills")[0].set_value("Happy").run()
    assert app.session_state.messages[-1]["turn"]["rating"] == "Happy"
    assert "Happy: 1" in [item.value for item in app.sidebar.markdown if "Happy:" in item.value][0]
    app.get("pills")[0].set_value("Not happy").run()
    assert app.session_state.messages[-1]["turn"]["rating"] == "Not happy"
    next(b for b in app.button if b.label == "Clear chat").click().run()
    assert not app.get("pills")
    assert not app.exception


def test_q_and_a_usage_gaps_are_visible_in_chat():
    def answer(question, previous):
        record_usage("Query embedding", "fixture", SimpleNamespace())
        return {"reply": "No supporting source found."}

    with patch("knowledge_base.knowledge_base_ready", return_value=True), patch(
        "qa_agent.ask_knowledge_base", side_effect=answer
    ):
        app = AppTest.from_file("../app.py", default_timeout=20).run()
        app.checkbox[0].check().run()
        app.chat_input[0].set_value("What is the course fee?").run()
    assert not app.exception
    assert any("Conversation cost unavailable" in entry.value for entry in app.sidebar.caption)
    assert app.sidebar.dataframe[0].value.iloc[0]["Stage"] == "Query embedding"
