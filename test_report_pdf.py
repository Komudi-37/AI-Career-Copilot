"""Does the downloaded PDF show the same proof as the page, with every character printed?"""
import re

from pypdf import PdfReader
from report_pdf import build_report_pdf
from test_app import analyse


def text_of(buf):
    pages = [page.extract_text() for page in PdfReader(buf).pages]
    return re.sub(r"\s+", " ", " ".join(pages))


def pdf_text(**data):
    return text_of(build_report_pdf(1, "Backend Engineer", 64, data))


def test_downloaded_pdf_shows_the_proof(user, monkeypatch, tmp_path):
    analyse(user, monkeypatch)
    response = user.get("/report/1/pdf")
    assert response.mimetype == "application/pdf"
    path = tmp_path / "report.pdf"
    path.write_bytes(response.data)
    text = text_of(path)
    assert "Skills with Evidence" in text
    assert text.count("it doesn't mention this skill") == 1
    assert text.count("quote could not be verified") == 1
    claims = text.split("Unsupported Claims")[1].split("Missing Skills")[0]
    assert "Kubernetes" in claims


def test_each_kind_of_evidence():
    text = pdf_text(skill_evidence=[
        {"skill": "Flask", "evidence": "Built an API in Flask", "status": "proven"},
        {"skill": "Docker", "evidence": "Docker, Git", "status": "skills_list"},
        {"skill": "SQL", "evidence": "wrote SQL", "verified": True},     # saved before `status`
        {"skill": "Go", "evidence": "wrote Go", "verified": False},
    ])
    assert 'Flask: "Built an API in Flask" •' in text
    assert """Docker: "Docker, Git" (only from your skills list, so it isn't proof)""" in text
    assert 'SQL: "wrote SQL" •' in text
    assert 'Go: "wrote Go" (quote could not be verified)' in text


def test_reports_without_proof_have_no_empty_sections():
    text = pdf_text(skills=["Python"], skill_evidence=[], unsupported_claims=None)
    assert "Skills with Evidence" not in text
    assert "Unsupported Claims" not in text


def test_special_characters_are_printed():
    text = pdf_text(roadmap=[
        "Create end\u2011to\u2011end and full\u2010stack apps",
        "2019–2021 — “cut costs” by ₹5 lakh → ≥40%…",
        "Łukasz’s café",
        "zero\u200bwidth and no\u00a0break",
    ])
    assert "end-to-end and full-stack apps" in text
    assert "2019–2021 — “cut costs” by ₹5 lakh → ≥40%…" in text
    assert "Łukasz’s café" in text
    assert "zerowidth and no break" in text
    assert "?" not in text


def test_markup_in_a_resume_is_printed_as_text():
    text = pdf_text(skill_evidence=[{"skill": "C++ & <b>C", "evidence": "a < b", "status": "proven"}])
    assert 'C++ & <b>C: "a < b"' in text
