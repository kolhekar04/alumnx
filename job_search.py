"""Read-only keyword and resume searches against the Alumnx Jobs MCP endpoint."""

import asyncio
import logging
import os
from pathlib import Path
import re
from urllib.parse import urlsplit

from dotenv import load_dotenv
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client

TOOL = "search_jobs_by_keyword"
RESUME_TOOL = "search_jobs_by_resume"
RESUME_EMPTY = "No active jobs matched this profile. Try a different fictional resume."
FAILED = "The job search failed. Please try again later."
EMPTY = "No active jobs matched that keyword. Try a different role or skill."

# HTTP request logging can include the personal endpoint path.
logging.getLogger("httpx").setLevel(logging.WARNING)
logging.getLogger("mcp.client.streamable_http").disabled = True


def clean_title(title: str) -> str:
    # Resume results put the employer after the closing bold delimiter.
    return re.sub(r"\*\*(.+?)\*\*", r"\1", title.strip()).strip()


def parse_jobs(body: str) -> dict:
    if body.strip().lower().startswith("no active jobs found"):
        return {"reply": EMPTY}

    jobs = []
    for block in re.split(r"(?m)^\d+\.\s+", body)[1:]:
        title, _, rest = block.strip().partition("\n")
        title = clean_title(title)
        details, marker, link = rest.rpartition("Apply:")
        link = link.strip()
        parsed = urlsplit(link)
        if (
            not marker or not title or not link.startswith("https://")
            or parsed.hostname not in {"alumnx.com", "www.alumnx.com", "jobs.alumnx.com"}
            or parsed.username is not None or any(char.isspace() for char in link)
        ):
            return {"reply": FAILED}
        jobs.append({"title": title, "details": details.strip(), "url": link})
    if not jobs:
        return {"reply": FAILED}
    return {"reply": "Alumnx Jobs", "jobs": jobs}


async def _search(endpoint: str, value: str, tool_name: str = TOOL) -> dict:
    fields = {TOOL: "keyword", RESUME_TOOL: "resumeText"}
    if tool_name not in fields:
        return {"reply": FAILED}
    field = fields[tool_name]
    async with streamable_http_client(endpoint) as (read, write, _):
        async with ClientSession(read, write) as session:
            await session.initialize()
            tools = (await session.list_tools()).tools
            tool = next((item for item in tools if item.name == tool_name), None)
            if tool is None:
                return {"reply": FAILED}
            schema = tool.inputSchema
            properties = schema.get("properties", {})
            if properties.get(field, {}).get("type") != "string":
                return {"reply": FAILED}
            arguments = {field: value}
            if properties.get("topN", {}).get("type") in {"number", "integer"}:
                arguments["topN"] = 5
            if set(schema.get("required", [])) - arguments.keys():
                return {"reply": FAILED}
            result = await session.call_tool(tool_name, arguments)
            if result.isError:
                return {"reply": FAILED}
            body = "\n".join(part.text for part in result.content if part.type == "text")
            result = parse_jobs(body)
            if tool_name == RESUME_TOOL and result["reply"] == EMPTY:
                return {"reply": RESUME_EMPTY}
            return result


def search_jobs(keyword: str) -> dict:
    keyword = keyword.strip()
    if not re.fullmatch(r"[\w .+#&/-]{1,80}", keyword) or re.search(r"\d{7}|://|\b(?:password|secret|confidential)\b", keyword, re.I):
        return {"reply": "Enter a short public job title or skill, such as Python or Data Engineer."}

    result = _run_tool(TOOL, keyword)
    if result["reply"] == EMPTY:
        return {"reply": f"No active jobs matched {keyword}. Try a different role or skill."}
    return result


def fresher_results(keyword: str, jobs: list[dict]) -> dict:
    confirmed = []
    unknown = 0
    for job in jobs:
        field = re.search(r"(?:^|[|\n])\s*Experience\s*:\s*([^|\n]*)", job["details"], re.I)
        value = field[1].strip() if field else ""
        bounds = re.fullmatch(r"(\d+)\s*(?:-|\u2013|\u2014|to)\s*(\d+)\s*(?:years?|yrs?)?", value, re.I)
        minimum = re.fullmatch(r"(\d+)\s*\+\s*(?:years?|yrs?)?", value, re.I)
        if bounds or minimum:
            if int((bounds or minimum)[1]) > 0:
                continue
        elif not re.fullmatch(r"freshers?", value, re.I):
            unknown += 1
            continue
        confirmed.append(job)
    reply = (f"Confirmed fresher matches for {keyword} in the latest results:" if confirmed
             else f"No confirmed fresher matches for {keyword} in the latest results.")
    if unknown:
        reply += f" Unverified experience requirements: {unknown}. These listings are excluded."
    return {"reply": reply, "jobs": confirmed}


def search_resume(summary: str) -> dict:
    return _run_tool(RESUME_TOOL, summary)


def _run_tool(tool_name: str, value: str) -> dict:
    load_dotenv(Path(__file__).with_name(".env"), interpolate=False)
    endpoint = os.getenv("ALUMNX_MCP_URL", "").strip()
    if not endpoint.startswith("https://api.alumnx.com/mcp/"):
        return {"reply": "The Alumnx Jobs connection needs configuration."}
    try:
        return asyncio.run(asyncio.wait_for(_search(endpoint, value, tool_name), timeout=25))
    except Exception:
        # Exception messages from the transport may contain the personal URL.
        return {"reply": FAILED}
