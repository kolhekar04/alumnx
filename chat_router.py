"""Route public chat requests locally before invoking any external service."""

from functools import lru_cache
import re
from typing import Literal, TypedDict

from langgraph.graph import END, START, StateGraph
from langsmith import tracing_context

import job_search
import qa_agent
import resume_match


class ChatState(TypedDict, total=False):
    prompt: str
    previous_topic: str
    previous_category: str
    mode: Literal["auto", "program", "keyword", "confirmed"]
    profile: resume_match.Profile
    keyword: str
    category: str
    reply: str
    jobs: list[dict]
    sources: list[dict]
    query: str


RESUME = re.compile(r"\b(?:resume|cv|résumé)\b", re.I)
JOB_WORD = re.compile(r"\b(?:jobs?|openings?|vacancies|roles?|positions?)\b", re.I)
SEARCH = re.compile(r"\b(?:find|show|list|search|recommend|looking for|openings?|vacancies|available jobs?)\b", re.I)
PROGRAM = re.compile(r"\b(?:guarantee\w*|curriculum|placement|program|training|course|talent hunt|job board|jobs board)\b", re.I)
ROLES = (
    "Data Analyst", "Data Engineer", "Data Scientist", "Software Engineer", "AI Engineer",
    "Frontend Developer", "Backend Developer", "Full Stack Developer", "DevOps Engineer",
    "Machine Learning Engineer", "Forward Deployed Engineer", "Product Manager", "FDE",
)
ASK_ROLE = "Which role or skill should I search for? Try Python or Data Engineer."
REVIEW = "Upload a fictional resume in the sidebar, choose Preview skills locally, then confirm the summary and select Find matching jobs."


def public_keyword(prompt: str) -> str:
    # Only a known role or skill can leave auto mode. Never forward the whole sentence.
    for term in (*ROLES, *resume_match.SKILLS):
        if re.search(r"(?<!\w)" + re.escape(term) + r"(?!\w)", prompt, re.I):
            return term
    return ""


def route(state: ChatState) -> ChatState:
    mode = state["mode"]
    question = state["prompt"].strip()
    if mode == "confirmed":
        return {"category": "Resume matching"}
    if len(question) > 500 or qa_agent.SENSITIVE_PATTERN.search(question):
        return {"category": "Clarification", "reply": "Please remove personal or confidential details and ask a short public question."}
    if mode == "keyword":
        return {"category": "Job search", "keyword": question}
    if mode == "program":
        return {"category": "Program Q&A"}
    if RESUME.search(question):
        return {"category": "Clarification", "reply": REVIEW}

    keyword = public_keyword(question)
    follow_up = bool(keyword) and state.get("previous_category") == "Job search" and (
        qa_agent.FOLLOW_UP.match(question) or question.casefold() == keyword.casefold()
    )
    if not PROGRAM.search(question) and (
        (JOB_WORD.search(question) and (SEARCH.search(question) or keyword))
        or follow_up or (keyword and SEARCH.search(question))
        or re.fullmatch(r"(?:jobs?|job search)[?.! ]*", question, re.I)
    ):
        if not keyword:
            return {"category": "Job search", "reply": ASK_ROLE}
        return {"category": "Job search", "keyword": keyword}
    if len(question.split()) < 2 or re.fullmatch(r"(?:hi|hello|hey|thanks)[!. ]*", question, re.I):
        return {"category": "Clarification", "reply": "Do you want program information, a job search, or resume matching?"}
    return {"category": "Program Q&A"}


@lru_cache(maxsize=1)
def build_router():
    def program(state):
        return qa_agent.ask_knowledge_base(state["prompt"], state.get("previous_topic", ""))

    def jobs(state):
        return job_search.search_jobs(state["keyword"])

    def resume(state):
        return resume_match.match_resume(state["profile"])

    graph = StateGraph(ChatState)
    graph.add_node("route", route)
    graph.add_node("program", program)
    graph.add_node("jobs", jobs)
    graph.add_node("resume", resume)
    graph.add_edge(START, "route")
    graph.add_conditional_edges("route", lambda state: "done" if state.get("reply") else state["category"], {
        "Program Q&A": "program", "Job search": "jobs", "Resume matching": "resume", "done": END,
    })
    for node in ("program", "jobs", "resume"):
        graph.add_edge(node, END)
    return graph.compile()


def respond(prompt: str, mode: str, history: list[dict]) -> ChatState:
    recent = history[-6:]
    topic = ""
    for message in reversed(recent):
        if message.get("turn", {}).get("category") in ("Job search", "Resume matching"):
            break
        if message.get("kb_topic"):
            topic = message["content"]
            break
    previous = recent[-1].get("turn", {}).get("category", "") if recent else ""
    with tracing_context(enabled=False):
        return build_router().invoke({
            "mode": mode, "prompt": prompt, "previous_topic": topic, "previous_category": previous,
        })


def confirmed_match(profile: resume_match.Profile) -> ChatState:
    with tracing_context(enabled=False):
        return build_router().invoke({"mode": "confirmed", "prompt": "", "profile": profile})
