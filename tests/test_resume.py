from io import BytesIO
from unittest.mock import MagicMock, patch

from docx import Document
from pypdf import PdfWriter
import pytest
from streamlit.testing.v1 import AppTest

from job_search import FAILED, RESUME_EMPTY
from resume_match import Profile, match_resume, preview_profile, rank_jobs, read_resume


def fictional_document():
    buffer = BytesIO()
    doc = Document()
    doc.add_paragraph("Example Person | fictional@example.org")
    doc.add_paragraph("5 years of experience")
    doc.add_table(rows=1, cols=1).cell(0, 0).text = "Python, SQL, AWS"
    doc.save(buffer)
    return buffer.getvalue()


def test_local_docx_preview_keeps_contacts_out_of_profile():
    profile = preview_profile("fictional.DOCX", fictional_document())
    assert profile == Profile(skills=["Python", "SQL", "AWS"], years=5)


def test_invalid_documents_and_scans_are_handled_locally():
    for name in ("broken.pdf", "broken.docx", "other.txt"):
        with pytest.raises(ValueError, match="readable"):
            read_resume(name, b"broken")
    pdf = PdfWriter()
    pdf.add_blank_page(width=300, height=300)
    stream = BytesIO()
    pdf.write(stream)
    with pytest.raises(ValueError, match="No text"):
        read_resume("scan.pdf", stream.getvalue())


def test_ranking_uses_skills_and_experience_and_keeps_links():
    jobs = [
        {"details": "Experience: Fresher | Skills: Python, SQL", "url": "first"},
        {"details": "Experience: 4-8 yrs | Skills: Python, SQL", "url": "second"},
        {"details": "Experience: 5+ yrs | Skills: Python", "url": "third"},
    ]
    ranked = rank_jobs(Profile(skills=["Python", "SQL"], years=5), jobs)
    assert [job["url"] for job in ranked] == ["second", "third", "first"]
    assert "Fresher (years unverified)" in ranked[-1]["reason"]
    assert "unverified" in rank_jobs(Profile(skills=["Python"], years=None), jobs)[0]["reason"]


@pytest.mark.parametrize("reply", [FAILED, RESUME_EMPTY])
def test_only_reviewed_fields_are_shared_and_service_status_survives(reply):
    profile = preview_profile("fictional.docx", fictional_document())
    client = MagicMock()
    client.models.generate_content.return_value.text = profile.model_dump_json()
    with patch("resume_match.create_gemini_client", return_value=client), patch(
        "resume_match.search_resume", return_value={"reply": reply}
    ) as portal:
        assert match_resume(profile) == {"reply": reply}
        assert client.models.generate_content.call_args.kwargs["contents"] == profile.model_dump_json()
        portal.assert_called_once_with("Skills: Python, SQL, AWS. Experience: 5 years.")


def test_unconfirmed_model_edits_never_reach_portal():
    client = MagicMock()
    client.models.generate_content.return_value.text = '{"skills":["SQL"], "years":9}'
    with patch("resume_match.create_gemini_client", return_value=client), patch(
        "resume_match.search_resume"
    ) as portal:
        assert "could not confirm" in match_resume(Profile(skills=["Python"], years=2))["reply"]
        portal.assert_not_called()


def test_sidebar_requires_confirmation_and_resets_on_removal():
    with patch("resume_match.match_resume", return_value={"reply": "Fictional matches"}) as match:
        app = AppTest.from_file("../app.py", default_timeout=20).run()
        app.file_uploader[0].set_value((
            "fictional.docx", fictional_document(),
            "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        )).run()
        next(b for b in app.button if b.label == "Preview skills locally").click().run()
        assert not app.exception
        assert next(b for b in app.button if b.label == "Find matching jobs").disabled
        match.assert_not_called()
        app.checkbox[0].check().run()
        next(b for b in app.button if b.label == "Find matching jobs").click().run()
        assert not app.exception
        match.assert_called_once_with(Profile(skills=["Python", "SQL", "AWS"], years=5))
        assert app.session_state.messages[-1]["content"] == "Fictional matches"
        app.file_uploader[0].set_value(None).run()
        assert "resume_preview" not in app.session_state


def test_internship_year_does_not_disqualify_fresher_without_bounds():
    jobs = [{"details": f"Experience: {label} | Skills: Python"} for label in
            ("Fresher", "Fresher (0-1 years)", "2+ years")]
    ranked = rank_jobs(Profile(skills=["Python"], years=1), jobs)
    assert "within range" in ranked[0]["reason"]
    assert "unverified" in ranked[1]["reason"]
    assert "outside range" in ranked[2]["reason"]
