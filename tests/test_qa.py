from pathlib import Path
from unittest.mock import Mock, patch

import pytest
from streamlit.testing.v1 import AppTest

from qa_agent import GroundedAnswer, NOT_FOUND, build_graph


PASSAGE = {
    "chunk_id": "plans",
    "heading": "The two plans",
    "source": "Alumnx AI Labs Company and Program Overview",
    "page": 7,
    "version": "overview-test",
    "content": "Standard costs ₹20,060 including GST.",
}
QUESTION = "What does the Standard Accelerator plan cost?"


def test_graph_retrieves_before_answering_and_returns_real_citation():
    embed = Mock(return_value=[0.1])
    retrieve = Mock(return_value=[PASSAGE])
    generate = Mock(return_value=GroundedAnswer(answer="₹20,060 including GST.", citations=[1]))
    result = build_graph(embed, retrieve, generate).invoke({"question": QUESTION})
    embed.assert_called_once_with(f"task: search result | query: {QUESTION}")
    retrieve.assert_called_once_with([0.1])
    generate.assert_called_once_with(QUESTION, [PASSAGE])
    assert result["sources"] == [PASSAGE]
    assert "20,060" in result["reply"]


@pytest.mark.parametrize("passages,citations", [([], []), ([PASSAGE], [2])])
def test_graph_refuses_to_return_answer_without_supported_citations(passages, citations):
    generate = Mock(return_value=GroundedAnswer(answer="Unsupported.", citations=citations))
    result = build_graph(Mock(), Mock(return_value=passages), generate).invoke({"question": QUESTION})
    assert result["reply"] == NOT_FOUND
    assert result["sources"] == []
    if not passages:
        generate.assert_not_called()


@pytest.mark.parametrize("question", ["hello", "Find jobs in Bengaluru", "My email is a@example.com"])
def test_graph_does_not_send_non_qa_inputs_to_the_model(question):
    provider = Mock()
    result = build_graph(provider, provider, provider).invoke({"question": question})
    assert result["reply"]
    provider.assert_not_called()


def test_follow_up_uses_only_previous_public_topic():
    question = "What about the fee?"
    embed = Mock()
    graph = build_graph(embed, Mock(return_value=[]), Mock())
    graph.invoke({"question": question, "previous_question": QUESTION})
    embed.assert_called_once_with(
        f"task: search result | query: Previous topic: {QUESTION}\nFollow-up: {question}"
    )


def test_chat_preview_shows_cited_source():
    app_path = Path(__file__).resolve().parents[1] / "app.py"
    with patch("knowledge_base.knowledge_base_ready", return_value=True), patch(
        "qa_agent.ask_knowledge_base",
        return_value={"reply": "₹20,060 including GST.", "sources": [PASSAGE], "query": QUESTION},
    ) as ask:
        app = AppTest.from_file(str(app_path)).run()
        app.checkbox[0].check().run()
        app.chat_input[0].set_value(QUESTION).run()

    assert not app.exception
    ask.assert_called_once_with(QUESTION, "")
    assert "20,060" in app.chat_message[-1].text[0].value
    assert "The two plans" in app.chat_message[-1].caption[0].value
    assert "p. 7" in app.chat_message[-1].caption[0].value
