"""Local resume preview and opt-in matching for fictional profiles."""

from io import BytesIO
from pathlib import Path
import re
from zipfile import ZipFile

from docx import Document
from google.genai import errors, types
from pydantic import BaseModel
from pypdf import PdfReader

from chat_insights import record_usage
from gemini_client import DEFAULT_GENERATION_MODEL, create_gemini_client
from job_search import search_resume
from smoke_test_gemini import error_category


SKILLS = (
    "Python", "SQL", "Java", "JavaScript", "TypeScript", "C++", "C#", "Go", "Rust",
    "React", "Node.js", "Angular", "Django", "Flask", "FastAPI", "Spring Boot",
    "AWS", "Azure", "GCP", "Docker", "Kubernetes", "Linux", "Git", "Terraform",
    "PostgreSQL", "MongoDB", "Redis", "Spark", "Kafka", "Power BI", "Tableau",
    "Excel", "Data Analysis", "Machine Learning", "Deep Learning", "PyTorch",
    "TensorFlow", "NLP", "Generative AI", "AI Agents", "LLMs", "RAG", "LangGraph",
    "LangChain", "MCP", "Vector Databases", "Automation", "Selenium", "Pandas",
)


class Profile(BaseModel):
    skills: list[str]
    years: int | None

    def summary(self) -> str:
        experience = "unspecified" if self.years is None else f"{self.years} years"
        return f"Skills: {', '.join(self.skills)}. Experience: {experience}."


def read_resume(name: str, data: bytes) -> str:
    if len(data) > 5_000_000:
        raise ValueError("Choose a file up to 5 MB.")
    stream = BytesIO(data)
    extension = Path(name).suffix.lower()
    try:
        if extension == ".pdf":
            pdf = PdfReader(stream)
            if pdf.is_encrypted or len(pdf.pages) > 10:
                raise ValueError()
            text = "\n".join(page.extract_text() or "" for page in pdf.pages)
        elif extension == ".docx":
            with ZipFile(stream) as archive:
                if sum(item.file_size for item in archive.infolist()) > 20_000_000:
                    raise ValueError()
            stream.seek(0)
            document = Document(stream)
            lines = [paragraph.text for paragraph in document.paragraphs]
            for table in document.tables:
                for row in table.rows:
                    lines.extend(cell.text for cell in row.cells)
            text = "\n".join(lines)
        else:
            raise ValueError()
    except Exception:
        raise ValueError("Choose a readable DOCX or an unlocked PDF of up to 10 pages.") from None
    if not text.strip():
        raise ValueError("No text found. For scanned PDFs, upload a text-based copy.")
    return text


def find_skills(text: str) -> list[str]:
    return [
        skill for skill in SKILLS
        if re.search(r"(?<!\w)" + re.escape(skill) + r"(?!\w)", text, re.I)
    ]


def preview_profile(name: str, data: bytes) -> Profile:
    text = read_resume(name, data)
    skills = find_skills(text)
    if not skills:
        raise ValueError("No supported skills found. Try a fictional resume with explicit skills.")
    years = re.findall(r"(?<![\d.])(\d{1,2})\+?\s*(?:years?|yrs?)\b", text, re.I)
    return Profile(skills=skills, years=max(map(int, years), default=None))


def rank_jobs(profile: Profile, jobs: list[dict]) -> list[dict]:
    def score(job):
        details = job["details"]
        fields = {}
        for part in details.split("|"):
            label, _, value = part.strip().partition(":")
            fields[label] = value.strip()
        skills = find_skills(fields.get("Skills", ""))
        overlap = [skill for skill in skills if skill in profile.skills]
        experience = fields.get("Experience", "")
        bounds = re.search(r"(\d+)\s*[-–]\s*(\d+)", experience)
        minimum = re.search(r"(\d+)\s*\+", experience)
        years = profile.years
        fit = None
        if years is not None:
            if bounds:
                fit = int(bounds[1]) <= years <= int(bounds[2])
            elif minimum:
                fit = years >= int(minimum[1])
        # A Fresher label alone gives no numeric limit or internship policy.
        explanation = "Shared skills: " + (", ".join(overlap) or "none identified")
        experience_note = {None: "unverified", True: "within range", False: "outside range"}[fit]
        if fit is None and "fresher" in experience.lower():
            experience_note = "Fresher (years unverified)"
        points = len(overlap) + {None: 0, True: 1, False: -1}[fit]
        # Where scores tie, prefer a confirmed fit, then unknown, then a numeric miss.
        return (points, fit is True, fit is None), dict(job, reason=f"{explanation} · Experience: {experience_note}")

    scored = sorted(map(score, jobs), key=lambda pair: pair[0], reverse=True)
    return [job for _, job in scored]


def match_resume(profile: Profile) -> dict:
    if not profile.skills or not set(profile.skills) <= set(SKILLS):
        return {"reply": "Review the skills in the local preview."}
    try:
        client = create_gemini_client()
        if client is None:
            return {"reply": "Configure Gemini to match a fictional profile."}
        with client:
            response = client.models.generate_content(
                model=DEFAULT_GENERATION_MODEL,
                contents=profile.model_dump_json(),
                config=types.GenerateContentConfig(
                    system_instruction="Extract the supplied skills and years of experience exactly. Keep null when years are unknown. Do not infer additional skills.",
                    response_mime_type="application/json",
                    response_schema=Profile,
                    max_output_tokens=512,
                ),
            )
        record_usage("Resume extraction", DEFAULT_GENERATION_MODEL, response)
        extracted = Profile.model_validate_json(response.text or "")
        if set(extracted.skills) != set(profile.skills) or extracted.years != profile.years:
            return {"reply": "Gemini could not confirm the preview. Please retry."}
    except errors.APIError as error:
        return {"reply": f"Resume matching failed ({error_category(error)})."}
    except Exception:
        return {"reply": "Could not process the fictional profile. Please try again."}

    result = search_resume(profile.summary())
    if result.get("jobs"):
        result["jobs"] = rank_jobs(profile, result["jobs"])
        result["reply"] = "Resume matches · One point per shared skill, plus one for matching experience or minus one outside the range."
    return result
