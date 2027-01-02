from pathlib import Path

from streamlit.testing.v1 import AppTest


APP = str(Path(__file__).resolve().parents[1] / "app.py")


def test_dark_mode_round_trip_across_chat_dashboard_and_refresh():
    app = AppTest.from_file(APP, default_timeout=30).run()
    assert not app.toggle(key="dark_mode").value
    app.chat_input[0].set_value("Fictional demo").run()
    app.toggle(key="dark_mode").set_value(True).run()
    assert not app.exception
    assert app.query_params["appearance"] == "dark"
    assert app.session_state.messages[0]["content"] == "Fictional demo"
    app.radio(key="workspace_view").set_value("Dashboard").run()
    app.radio(key="insights_scope").set_value("Sample data").run()
    assert not app.exception and app.toggle(key="dark_mode").value
    app.radio(key="workspace_view").set_value("Chat").run()
    app.toggle(key="dark_mode").set_value(False).run()
    assert not app.exception
    assert "appearance" not in app.query_params
    assert len(app.session_state.messages) == 2


def test_signed_out_user_can_open_dark_mode_before_login(monkeypatch):
    monkeypatch.setenv("ALUMNX_REQUIRE_SIGN_IN", "true")
    app = AppTest.from_file(APP, default_timeout=30)
    app.query_params["appearance"] = "dark"
    app.run()
    assert not app.exception and app.toggle(key="dark_mode").value
    assert not app.chat_input and len(app.text_input) == 2
