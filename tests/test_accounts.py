from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

import httpx
import pytest
from streamlit.testing.v1 import AppTest

import accounts


APP = str(Path(__file__).resolve().parents[1] / "app.py")
QUESTION = {"role": "user", "content": "What is the fee?", "kb_topic": True}
ANSWER = {
    "role": "assistant", "content": "See the pricing section.", "time": "10:15 AM",
    "sources": [{"heading": "Fees", "source": "Overview", "version": "v1", "page": 7,
                 "content": "Do not duplicate passage text"}],
    "jobs": [{"title": "Engineer", "details": "Python", "url": "https://alumnx.com/jobs/demo",
              "reason": "Shared skills: Python"}],
}


def test_save_only_includes_visible_messages_and_public_metadata():
    with patch("accounts.request") as request:
        accounts.save_chat("local-token", [dict(QUESTION, resume=b"file"), ANSWER])
        assert request.call_args.kwargs["token"] == "local-token"
        body = request.call_args.kwargs["body"]
        assert list(body) == ["messages"]
        question, reply = body["messages"]
        assert question["kb_topic"] and "resume" not in question
        assert reply == dict(ANSWER, kb_topic=False, sources=[
            {"heading": "Fees", "source": "Overview", "page": 7, "version": "v1"}
        ])


@pytest.mark.parametrize("url", ["https://example.com/apply", "javascript:alert(1)"])
def test_invalid_stored_links_are_rejected(url):
    data = dict(ANSWER, jobs=[dict(ANSWER["jobs"][0], url=url)])
    with pytest.raises(accounts.AccountError):
        accounts.snapshot([data])


def test_supabase_uses_session_token_and_hides_error_details(monkeypatch):
    monkeypatch.setenv("SUPABASE_URL", "https://fictional.supabase.co")
    monkeypatch.setenv("SUPABASE_KEY", "fictional-key")
    response = httpx.Response(401, json={"message": "hidden-detail"})
    with patch("accounts.httpx.request", return_value=response) as request:
        with pytest.raises(accounts.AccountError, match="session expired") as caught:
            accounts.list_chats("fictional-token")
        assert "hidden-detail" not in str(caught.value)
        assert request.call_args.kwargs["headers"]["Authorization"] == "Bearer fictional-token"


def test_email_confirmation_does_not_create_a_session():
    with patch("accounts.request", return_value={"user": {}}):
        assert accounts.authenticate("demo@example.org", "fiction", register=True) is None


def test_account_controls_save_reopen_delete_and_clear_on_logout():
    chat_id = str(uuid4())
    saved = {}

    def save(token, messages):
        assert token == "test-session"
        saved[chat_id] = accounts.snapshot(messages)

    row = {"saved_at": "2027-01-01T12:00:00Z", "started": "2027-01-01T08:11:00Z",
           "opening": "Demo question"}

    def rename(token, key, title):
        assert (token, key) == ("test-session", chat_id)
        row["title"] = title

    with patch("accounts.rename_chat", side_effect=rename), patch("accounts.authenticate", return_value="test-session"), patch(
        "accounts.save_chat", side_effect=save
    ), patch("accounts.list_chats", side_effect=lambda token: dict.fromkeys(saved, row)), patch(
        "accounts.load_chat", side_effect=lambda token, key: saved[key]
    ), patch("accounts.delete_chat", side_effect=lambda token, key: saved.pop(key)), patch(
        "accounts.sign_out"
    ) as logout:
        app = AppTest.from_file(APP, default_timeout=20).run()

        def click(label):
            next(button for button in app.button if button.label == label).click().run()
            assert not app.exception

        app.chat_input[0].set_value("Demo question").run()
        app.text_input[0].set_value("demo@example.org")
        app.text_input[1].set_value("fictional-password")
        click("Sign in")
        assert not saved
        click("Save a copy")
        assert app.selectbox(key="selected_chat").options == ["Demo question"]
        assert any("Started:" in item.value for item in app.text)
        next(w for w in app.text_input if w.label == "Chat name").set_value("Python shortlist")
        click("Save name")
        assert app.selectbox(key="selected_chat").options == ["Python shortlist"]
        click("Clear chat")
        assert not app.session_state.messages and saved
        click("Open saved chat")
        assert app.session_state.messages[0]["content"] == "Demo question"
        click("Delete saved copy")
        assert not saved
        click("Sign out")
        logout.assert_called_once_with("test-session")
        assert "account_token" not in app.session_state
        assert app.session_state.messages == []


@pytest.mark.parametrize("status,code,label", [
    (429, "over_email_send_rate_limit", "Email sending limit"),
    (429, "over_request_rate_limit", "Too many requests"),
    (400, "email_address_not_authorized", "custom SMTP"),
])
def test_signup_messages_do_not_leak_details(monkeypatch, status, code, label):
    monkeypatch.setenv("SUPABASE_URL", "https://fictional.supabase.co")
    monkeypatch.setenv("SUPABASE_KEY", "fictional-key")
    response = httpx.Response(status, json={"code": code, "message": "hidden-detail"}, headers={"Retry-After": "90"})
    with patch("accounts.httpx.request", return_value=response):
        with pytest.raises(accounts.AccountError, match=label) as caught:
            accounts.authenticate("demo@example.org", "fixture", register=True)
        assert "hidden-detail" not in str(caught.value)
        if status == 429:
            assert "90 seconds" in str(caught.value)


def test_signup_cooldown_blocks_repeat_email_but_allows_login():
    with patch("accounts.authenticate", side_effect=[None, "fixture"]), patch("accounts.list_chats", return_value={}):
        app = AppTest.from_file("../app.py", default_timeout=30).run()

        def submit(label):
            app.text_input[0].set_value("demo@example.org")
            app.text_input[1].set_value("fixture-password")
            next(button for button in app.button if button.label == label).click().run()
            assert not app.exception

        submit("Create account")
        submit("Create account")
        assert any("before requesting another" in message.value for message in app.warning)
        submit("Sign in")
        assert app.session_state.account_token == "fixture"


def test_message_times_follow_browser_zone_after_reload():
    from chat_insights import message_time

    question, reply = accounts.snapshot([
        dict(QUESTION, sent_at="2027-01-02T18:29:00Z"),
        dict(ANSWER, turn={"category": "Program Q&A", "created_at": "2027-01-02T18:30:00Z"}),
    ])
    assert message_time(question, "Asia/Kolkata") == "11:59 PM"
    assert message_time(reply, "Asia/Kolkata") == "12:00 AM"
    assert message_time(reply, "America/New_York") == "01:30 PM"
    assert message_time(reply, None) == "06:30 PM UTC"
    assert message_time(ANSWER, "Asia/Kolkata") == "10:15 AM"


def test_rename_only_changes_title():
    chat_id = str(uuid4())
    with patch("accounts.request", return_value=[{"id": chat_id}]) as request:
        accounts.rename_chat("demo", chat_id, "  Interview preparation  ")
        request.assert_called_once_with("PATCH", accounts.CHATS, token="demo",
                                        params={"id": f"eq.{chat_id}", "select": "id"},
                                        body={"title": "Interview preparation"})
        for title in ("  ", "x" * 81):
            with pytest.raises(accounts.AccountError):
                accounts.rename_chat("demo", chat_id, title)
        request.assert_called_once()


def test_hosted_guest_access_and_account_boundary(monkeypatch):
    monkeypatch.setenv("ALUMNX_REQUIRE_SIGN_IN", "true")
    with patch("accounts.request") as request, patch(
        "qa_agent.ask_knowledge_base", return_value={"reply": "Public program answer"}
    ) as qa, patch("job_search.search_jobs", return_value={"reply": "Demo jobs"}) as jobs:
        app = AppTest.from_file(APP, default_timeout=30).run()

        def click(label):
            next(b for b in app.button if b.label == label).click().run()
            assert not app.exception

        assert app.button(key="continue_guest").label == "Continue as guest"
        click("Already have an account? Sign in")
        click("Continue as guest")
        assert app.radio(key="workspace_view").value == "Chat"
        assert not app.text_input and app.file_uploader
        assert not any(b.label in ("Save a copy", "Open saved chat", "Delete saved copy") for b in app.button)
        question = "Which programs are available?"
        app.chat_input[0].set_value(question).run()
        qa.assert_called_once_with(question, "")
        app.get("pills")[0].set_value("Happy").run()
        click("New chat")
        app.chat_input[0].set_value("Find Python jobs").run()
        jobs.assert_called_once_with("Python")
        app.radio(key="workspace_view").set_value("Dashboard").run()
        assert not app.exception and not app.chat_input and not app.file_uploader
        assert app.radio(key="insights_scope").options == ["Current session", "Sample data"]
        assert app.metric[1].value == "2"
        assert app.session_state.guest_chats[0][-1]["turn"]["rating"] == "Happy"
        app.radio(key="insights_scope").set_value("Sample data").run()
        assert not app.exception and any("Sample data" in c.value for c in app.caption)
        click("End guest session")
        assert not app.chat_input and not app.session_state.messages
        assert "guest_chats" not in app.session_state
        request.assert_not_called()
        with patch("accounts.authenticate", return_value="example"), patch("accounts.list_chats", return_value={}):
            app.text_input[0].set_value("demo@example.org")
            app.text_input[1].set_value("fictional-password")
            click("Sign in")
            assert app.session_state.account_token == "example"
            assert not app.session_state.messages
            assert any(b.label == "Save a copy" for b in app.button)
