from unittest.mock import patch

import pytest
from streamlit.testing.v1 import AppTest

from chat_router import confirmed_match, respond
from resume_match import Profile


@pytest.mark.parametrize("prompt,expected", [
    ("Find Python jobs", "Python"),
    ("Show me openings for C++", "C++"),
    ("List data engineer vacancies", "Data Engineer"),
    ("Search for jobs in SQL", "SQL"),
])
def test_only_public_keyword_is_forwarded(prompt, expected):
    with patch("job_search.search_jobs", return_value={"reply": "Demo roles"}) as search, patch(
        "qa_agent.ask_knowledge_base"
    ) as provider:
        result = respond(prompt, "auto", [])
        search.assert_called_once_with(expected)
        provider.assert_not_called()
        assert result["category"] == "Job search"


@pytest.mark.parametrize("prompt", ["Show jobs", "Match my resume", "Find Python jobs for a@example.org", "Hi"])
def test_ambiguous_or_private_requests_never_call_external_services(prompt):
    with patch("qa_agent.ask_knowledge_base") as qa, patch("job_search.search_jobs") as jobs, patch(
        "resume_match.match_resume"
    ) as resume:
        assert respond(prompt, "auto", [])["reply"]
        qa.assert_not_called()
        jobs.assert_not_called()
        resume.assert_not_called()


def test_program_context_stops_at_job_search():
    history = [{"role": "user", "content": "Tell me about the Accelerator", "kb_topic": True},
               {"role": "assistant", "turn": {"category": "Program Q&A"}}]
    with patch("qa_agent.ask_knowledge_base", return_value={"reply": "Demo"}) as qa:
        respond("Does it guarantee a job?", "auto", history)
        qa.assert_called_once_with("Does it guarantee a job?", history[0]["content"])
        history.append({"role": "assistant", "turn": {"category": "Job search"}})
        respond("What about the fee?", "auto", history)
        qa.assert_called_with("What about the fee?", "")
        with patch("job_search.search_jobs", return_value={"reply": "Demo roles"}) as search:
            respond("What about SQL?", "auto", history)
            search.assert_called_once_with("SQL")


def test_reviewed_resume_button_calls_matching_once():
    profile = Profile(skills=["Python"], years=2)
    with patch("resume_match.match_resume", return_value={"reply": "Demo profile"}) as match:
        assert confirmed_match(profile)["category"] == "Resume matching"
        match.assert_called_once_with(profile)


def test_same_chat_can_switch_between_search_and_program_questions():
    with patch("job_search.search_jobs", return_value={"reply": "Example result"}) as search, patch(
        "qa_agent.ask_knowledge_base", return_value={"reply": "Example response"}
    ) as qa, patch("knowledge_base.knowledge_base_ready", return_value=True):
        app = AppTest.from_file("../app.py", default_timeout=25).run()
        next(t for t in app.toggle if t.label == "Auto-route public messages").set_value(True).run()
        app.chat_input[0].set_value("Find Python jobs").run()
        app.chat_input[0].set_value("What does the Accelerator cost?").run()
        assert not app.exception
        search.assert_called_once_with("Python")
        qa.assert_called_once_with("What does the Accelerator cost?", "")
        assert [m["turn"]["category"] for m in app.session_state.messages if m.get("turn")] == [
            "Job search", "Program Q&A",
        ]


@pytest.mark.parametrize("answer,expected", [
    ("Programs: 1. Cloud Studio: projects. 2. Design Lab: workshops.", "Design Lab"),
    ("1. Design Lab\n2. Cloud Studio", "Cloud Studio"),
    ("Alumnx offers Cloud Studio, Design Lab, and Data School.", "Design Lab"),
])
def test_ordinal_uses_display_order_and_requires_fresh_evidence(answer, expected):
    import qa_agent

    history = [
        {"role": "user", "content": "What programs does Alumnx AI Labs offer?", "kb_topic": True},
        {"role": "assistant", "content": answer, "sources": [{"heading": "Programs"}],
         "turn": {"category": "Program Q&A"}},
    ]
    with patch("qa_agent.create_gemini_client"), patch("qa_agent.embed_text") as embed, \
            patch("qa_agent.match_passages", return_value=[]), patch("qa_agent.generate_answer") as generate:
        result = respond("Who is the second one designed for? Cite the source.", "auto", history)
        assert embed.call_args.args[-1].endswith(f"Who is {expected} designed for? Cite the source.")
        assert result["reply"] == qa_agent.NOT_FOUND
        generate.assert_not_called()
