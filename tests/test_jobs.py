from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from streamlit.testing.v1 import AppTest

from job_search import EMPTY, FAILED, TOOL, _search, parse_jobs, search_jobs


LINK = "https://alumnx.com/jobs/fictional?role=Python&via=portal"
BODY = f'Here are jobs matching "Python":\n\n1. **Python Engineer**\n   Mode: hybrid\n   Apply: {LINK}'


def test_portal_results_keep_exact_links():
    assert parse_jobs(BODY)["jobs"] == [
        {"title": "Python Engineer", "details": "Mode: hybrid", "url": LINK}
    ]
    assert parse_jobs("No active jobs found matching Python.")["reply"] == EMPTY
    assert parse_jobs("Unexpected server reply")["reply"] == FAILED
    assert parse_jobs(BODY.replace("alumnx.com", "example.org"))["reply"] == FAILED


@pytest.mark.parametrize("keyword", ["name@example.com", "1234567890", "x" * 81, " "])
def test_private_or_invalid_keywords_stay_local(keyword):
    with patch("job_search._search") as remote:
        assert "public job title" in search_jobs(keyword)["reply"]
        remote.assert_not_called()


def test_mcp_checks_schema_before_calling_the_keyword_tool():
    import asyncio

    session = AsyncMock()
    schema = {"properties": {"keyword": {"type": "string"}, "topN": {"type": "integer"}}}
    session.list_tools.return_value = SimpleNamespace(tools=[SimpleNamespace(name=TOOL, inputSchema=schema)])
    session.call_tool.return_value = SimpleNamespace(
        isError=False, content=[SimpleNamespace(type="text", text=BODY)]
    )
    transport = MagicMock()
    transport.__aenter__.return_value = (None, None, None)
    with patch("job_search.streamable_http_client", return_value=transport), patch(
        "job_search.ClientSession"
    ) as client:
        client.return_value.__aenter__.return_value = session
        assert asyncio.run(_search("fictional", "Python"))["jobs"][0]["url"] == LINK
        session.call_tool.assert_awaited_once_with(TOOL, {"keyword": "Python", "topN": 5})
        schema["required"] = ["another_input"]
        assert asyncio.run(_search("fictional", "Python"))["reply"] == FAILED
        assert session.call_tool.await_count == 1


def test_job_chat_uses_keyword_only_and_keeps_results():
    with patch("job_search.search_jobs", return_value=parse_jobs(BODY)) as search:
        app = AppTest.from_file("../app.py", default_timeout=20).run()
        next(t for t in app.toggle if t.label == "Search jobs by keyword").set_value(True).run()
        app.chat_input[0].set_value("Python").run()
        assert not app.exception
        search.assert_called_once_with("Python")
        assert app.session_state.messages[-1]["jobs"][0]["url"] == LINK
        assert app.chat_message[-1].text[0].value == "Python Engineer"


def test_resume_title_keeps_company_and_portal_link():
    body = BODY.replace("**Python Engineer**", "**C++ Engineer (AI)** at Demo Labs")
    job = parse_jobs(body)["jobs"][0]
    assert job["title"] == "C++ Engineer (AI) at Demo Labs"
    assert job["url"] == LINK
