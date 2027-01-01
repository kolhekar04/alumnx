from unittest.mock import patch

from streamlit.testing.v1 import AppTest

import accounts
from chat_insights import Turn, Usage
from dashboard import collect_turns, summarize


def reply(turn):
    return {"role": "assistant", "content": "Demo", "turn": turn.model_dump(mode="json")}


def test_latest_saved_rating_wins_without_double_counting(monkeypatch):
    monkeypatch.setenv("GENERATION_INR_PER_MILLION_INPUT", "10")
    monkeypatch.setenv("GENERATION_INR_PER_MILLION_OUTPUT", "20")
    turn = Turn(category="Program Q&A", rating="Neutral", usage=[
        Usage(stage="Answer", model="demo", inputs=100, outputs=25, total=125)
    ])
    old = reply(turn)
    turn.rating = "Happy"
    current = reply(turn)
    turns = collect_turns([("Today", [current]), ("Yesterday", [old])])
    queries, stages, cost = summarize(turns)
    assert len(queries) == len(stages) == 1
    assert queries[0]["Rating"] == "Happy"
    assert stages[0]["Reported tokens"] == 125
    assert float(cost) == 0.0015


def test_missing_provider_counts_keep_total_unknown():
    turn = Turn(category="Program Q&A", usage=[Usage(stage="Query embedding", model="fixture")])
    queries, calls, cost = summarize([("Chat", turn)])
    assert cost is None and queries[0]["Est. INR"] is None
    assert calls[0]["Reported tokens"] is None


def test_guest_dashboard_preserves_chat_and_never_loads_other_users():
    with patch("accounts.dashboard_chats") as fetch:
        app = AppTest.from_file("../app.py", default_timeout=30).run()
        app.chat_input[0].set_value("Demo entry").run()
        app.get("pills")[0].set_value("Happy").run()
        app.radio(key="workspace_view").set_value("Dashboard").run()
        assert not app.exception
        assert app.metric[1].label == "Total queries"
        assert app.metric[1].value == "1"
        assert app.session_state.messages[-1]["turn"]["rating"] == "Happy"
        app.radio(key="insights_scope").set_value("Saved chats").run()
        assert "Sign in" in app.info[0].value
        fetch.assert_not_called()
        app.radio(key="workspace_view").set_value("Chat").run()
        assert not app.exception
        assert app.session_state.messages[-1]["turn"]["rating"] == "Happy"


def test_saved_history_reader_uses_user_token_and_validates_rows():
    row = {"saved_at": "2027-01-01T14:02:12+00:00", "messages": [reply(Turn(category="Demo chat"))]}
    with patch("accounts.request", return_value=[row]) as fetch:
        chats = accounts.dashboard_chats("fictional")
        assert len(chats) == 1
        assert fetch.call_args.kwargs["token"] == "fictional"
        assert fetch.call_args.kwargs["params"]["limit"] == 50
        assert "14:02:12 UTC" in chats[0][0]


def test_saved_dashboard_uses_only_the_selected_conversation():
    turns = [reply(Turn(category="Demo chat")), reply(Turn(category="Job search"))]
    with patch("accounts.list_chats", return_value={}), patch(
        "accounts.dashboard_chats", return_value=[("Today", turns), ("Yesterday", turns[:1])]
    ) as fetch:
        app = AppTest.from_file("../app.py", default_timeout=30)
        app.session_state.account_token = "fictional"
        app.run()
        app.radio(key="workspace_view").set_value("Dashboard").run()
        fetch.assert_not_called()
        app.radio(key="insights_scope").set_value("Saved chats").run()
        assert not app.exception
        assert app.metric[0].value == "1"
        assert app.metric[1].value == "2"
        app.selectbox[0].set_value("Yesterday").run()
        assert app.metric[0].value == "1"
        assert app.metric[1].value == "1"
        fetch.assert_called_with("fictional")




def test_activity_preserves_turn_dates_and_attributes_questions_to_replies():
    from datetime import datetime, timezone
    from dashboard import activity, category, feedback

    turn = Turn(category="Program Q&A", created_at=datetime(2026, 12, 2, 11, 0, tzinfo=timezone.utc))
    history = [{"role": "user", "content": "When does the next cohort start?"}, reply(turn)]
    entry = activity([("1. 10 Dec 2026, 10:00:00 UTC", accounts.snapshot(history))])[0]
    assert entry.day.isoformat() == "2026-12-02"
    assert entry.prompt == history[0]["content"]
    assert category(entry) == "Admissions & cohorts"
    assert feedback(entry)[1] == "Local VADER"
    entry.turn.rating = "Happy"
    assert feedback(entry) == ("Happy", "Human provided")


def test_demo_dashboard_uses_its_own_data_and_date_filter():
    from datetime import date

    with patch("accounts.dashboard_chats") as fetch:
        app = AppTest.from_file("../app.py", default_timeout=30).run()
        app.radio(key="workspace_view").set_value("Dashboard").run()
        app.radio(key="insights_scope").set_value("Sample data").run()
        assert not app.exception
        original = int(app.metric[1].value)
        assert original > 10
        assert app.metric[3].value.startswith(chr(8377))
        day = date(2026, 12, 5)
        app.date_input[0].set_value((day, day)).run()
        assert not app.exception
        assert 0 < int(app.metric[1].value) < original
        assert not app.session_state.messages
        fetch.assert_not_called()


def test_legacy_copy_uses_save_date_and_escapes_the_prompt():
    from dashboard import activity, recent

    demo = Turn(category="Demo chat")
    history = [{"role": "user", "content": "<img src=x onerror=alert(1)>"}, reply(demo)]
    entries = activity([("1. 05 Dec 2026, 00:00:00 UTC", history)])
    assert entries[0].day.isoformat() == "2026-12-05"
    with patch("dashboard.st.html") as html:
        recent(entries, [{"Est. INR": None}], [("Neutral", "Local VADER")])
        assert "<img" not in html.call_args.args[0]
        assert "&lt;img" in html.call_args.args[0]
