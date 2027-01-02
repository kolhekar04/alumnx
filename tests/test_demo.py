from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import pytest
from streamlit.testing.v1 import AppTest


APP_PATH = Path(__file__).resolve().parents[1] / "app.py"


def test_demo_chat_preserves_and_clears_session_history():
    app = AppTest.from_file(str(APP_PATH)).run()
    assert not app.exception
    assert "Demo chat" in app.info[0].value

    for question in ("First question", "Follow-up question"):
        app.chat_input[0].set_value(question).run()

    assert not app.exception
    assert [message["role"] for message in app.session_state.messages] == [
        "user", "assistant", "user", "assistant",
    ]
    assert [message.markdown[0].value for message in app.chat_message if message.name == "user"] == [
        "First question", "Follow-up question",
    ]
    other_session = AppTest.from_file(str(APP_PATH)).run()
    assert other_session.session_state.messages == []

    next(b for b in app.button if b.label == "Clear chat").click().run()
    assert not app.exception
    assert app.session_state.messages == []


@pytest.mark.parametrize("filename", ["fictional.pdf", "fictional.docx"])
def test_demo_acknowledges_resume_attachment(filename):
    # Mock the uploaded file so the check also runs on older AppTest versions.
    with patch("streamlit.file_uploader", return_value=SimpleNamespace(name=filename)) as upload:
        app = AppTest.from_file(str(APP_PATH)).run()
        assert not app.exception
        assert upload.call_args.kwargs["type"] == ["pdf", "docx"]
        assert app.success[0].value == f"Attached: {filename}"

        app.chat_input[0].set_value("Check my fictional resume").run()
        assert not app.exception
        assert "Your resume is attached" in app.chat_message[-1].markdown[0].value
