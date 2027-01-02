"""Route public chat requests locally before invoking any external service."""

from functools import lru_cache
import re
from typing import Literal, TypedDict

from langgraph.config import get_stream_writer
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
    last_keyword: str
    last_jobs: list[dict]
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
    "business analyst", "financial analyst", "systems analyst",
    "Data Analyst", "Data Engineer", "Data Scientist", "Software Engineer", "AI Engineer",
    "Frontend Developer", "Backend Developer", "Full Stack Developer", "DevOps Engineer",
    "Machine Learning Engineer", "Forward Deployed Engineer", "Product Manager", "FDE", "analyst",
)
ASK_ROLE = "Which role or skill should I search for? Try Python or Data Engineer."
REVIEW = "Upload a fictional resume in the sidebar, choose Preview skills locally, then confirm the summary and select Find matching jobs."


def public_keyword(prompt: str) -> str:
    # Only a known role or skill can leave auto mode. Never forward the whole sentence.
    for term in (*ROLES, *resume_match.SKILLS):
        if re.search(r"(?<!\w)" + re.escape(term) + r"(?!\w)", prompt, re.I):
            return term
    return ""


FRESHER = re.compile(r"\bfreshers?\b", re.I)


def latest_search(history):
    for message in reversed(history):
        if message.get("role") != "assistant" or message.get("turn", {}).get("category") != "Job search":
            continue
        if message.get("job_keyword"):
            return message["job_keyword"], message.get("jobs", [])
    return "", []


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

    if PROGRAM.search(question) or re.search(r"\balumnx\b.*\b(?:labs|programs?|courses?|accelerator|mentorship)\b", question, re.I):
        return {"category": "Program Q&A"}
    keyword = public_keyword(question)
    if FRESHER.search(question) and (JOB_WORD.search(question) or not keyword or SEARCH.search(question)):
        if not keyword or keyword.casefold() == state.get("last_keyword", "").casefold():
            if not state.get("last_keyword"):
                return {"category": "Job search", "reply": ASK_ROLE}
            return {"category": "Job search", **job_search.fresher_results(
                state["last_keyword"], state["last_jobs"]
            )}
        return {"category": "Job search", "keyword": keyword}
    follow_up = bool(keyword) and state.get("previous_category") == "Job search" and (
        qa_agent.FOLLOW_UP.match(question) or question.casefold() == keyword.casefold()
    )
    if (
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
        keyword = state["keyword"]
        get_stream_writer()("search")
        result = job_search.search_jobs(keyword)
        if result.get("jobs") and state["mode"] == "auto" and FRESHER.search(state["prompt"]):
            return job_search.fresher_results(keyword, result["jobs"])
        return result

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


ORDINAL = re.compile(
    r'\b(?:the\s+)?(first|second|third|fourth|fifth|sixth|1st|2nd|3rd|4th|5th|6th)'
    r'\s+(?:one|program|course|item|option)\b', re.I
)


def resolve_program_reference(prompt, history):
    reference = ORDINAL.search(prompt)
    if not reference:
        return prompt
    ordinal = reference[1].lower()
    position = int(ordinal[0]) if ordinal[0].isdigit() else (
        "first", "second", "third", "fourth", "fifth", "sixth"
    ).index(ordinal) + 1
    for message in reversed(history):
        if message.get("role") != "assistant":
            continue
        if not message.get("sources") or message.get("turn", {}).get("category") != "Program Q&A":
            break
        answer = message["content"]
        # The model sometimes puts the entire numbered list on one line.
        items = re.split(r"(?<!\S)\d+[.)][ \t]+", answer)[1:]
        if not items:
            items = re.findall(r"(?m)^[ \t]*[-*?][ \t]+(.+)", answer)
        if not items:
            intro = re.search(r"\b(?:offers?|includes?|provides?|programs? are)\s*:?\s+|:\s+", answer, re.I)
            if not intro:
                break
            listing = answer[intro.end():].split(". ")[0].strip().rstrip(".")
            items = re.split(r"\s*(?:[,;]\s*(?:and\s+)?|\s+and\s+)", listing)
        if len(items) < max(2, position):
            break
        name = re.split(r"\s+[-??]\s+|:|\.\s+|\s+\(", items[position-1])[0].strip(" *.")
        name = re.sub(r"^(?:an?|the)\s+", "", name, flags=re.I)
        if not name or len(name) > 100 or qa_agent.SENSITIVE_PATTERN.search(name):
            break
        return prompt[:reference.start()] + name + prompt[reference.end():]
    return ""


def respond(prompt: str, mode: str, history: list[dict], *, on_search=None) -> ChatState:
    recent = history[-6:]
    topic = ""
    for message in reversed(recent):
        if message.get("turn", {}).get("category") in ("Job search", "Resume matching"):
            break
        if message.get("kb_topic"):
            topic = message["content"]
            break
    previous = recent[-1].get("turn", {}).get("category", "") if recent else ""
    if (mode in ("auto", "program") and len(prompt) <= 500
            and not qa_agent.SENSITIVE_PATTERN.search(prompt) and not JOB_WORD.search(prompt)):
        resolved = resolve_program_reference(prompt, recent)
        if not resolved and previous == "Program Q&A":
            return {"category": "Clarification", "reply": "Which program do you mean? Please name it."}
        if resolved and resolved != prompt:
            prompt = resolved
            topic = ""
    last_keyword, last_jobs = latest_search(history) if mode == "auto" and FRESHER.search(prompt) else ("", [])
    state = ChatState(mode=mode, prompt=prompt, previous_topic=topic, previous_category=previous,
                      last_keyword=last_keyword, last_jobs=last_jobs)
    with tracing_context(enabled=False):
        if not on_search:
            return build_router().invoke(state)
        for kind, update in build_router().stream(state, stream_mode=["custom", "values"]):
            if kind == "custom" and update == "search":
                on_search()
            elif kind == "values":
                result = update
        return result


def confirmed_match(profile: resume_match.Profile) -> ChatState:
    with tracing_context(enabled=False):
        return build_router().invoke({"mode": "confirmed", "prompt": "", "profile": profile})
