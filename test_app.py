"""The main pages, run against a temporary database and a fake AI reply."""
import json

import ai
import models
from db import SessionLocal

RESUME = (
    "EXPERIENCE\nBuilt 12 REST endpoints in Flask for an inventory dashboard.\n\n"
    "SKILLS\nFlask, Kubernetes"
)

AI_REPLY = {
    "score": 64,
    "score_reason": "Solid Flask work, little cloud experience.",
    "skills": ["Flask"],
    "skill_evidence": [
        {"skill": "Flask", "evidence": "Built 12 REST endpoints in Flask"},
        {"skill": "Kubernetes", "evidence": "for an inventory dashboard"},
        {"skill": "Docker", "evidence": "Shipped Docker images every day"},
    ],
    "unsupported_claims": [],
    "missing_skills": ["Docker"],
    "roadmap": ["Learn Docker"],
    "interview_questions": ["How did you design the endpoints?"],
}


def analyse(client, monkeypatch, reply=AI_REPLY):
    monkeypatch.setattr(ai, "call_gemini", lambda prompt: json.dumps(reply))
    return client.post("/dashboard", data={"resume": RESUME, "role": "Backend Engineer"},
                       follow_redirects=True)


def test_pages_need_a_login(client):
    for path in ("/dashboard", "/history", "/privacy", "/report/1/pdf"):
        response = client.get(path)
        assert response.status_code == 302
        assert response.location == "/login"


def test_wrong_password_is_refused(user):
    user.get("/logout")
    response = user.post("/login", data={"email": "asha@example.com", "password": "wrong"})
    assert b"Invalid email or password" in response.data
    assert user.get("/dashboard").status_code == 302


def test_analysis_is_checked_shown_and_saved(user, monkeypatch):
    page = analyse(user, monkeypatch).get_data(as_text=True)
    assert "64/100" in page
    # only the first quote is proof
    assert page.count('<mark class="evidence">') == 1
    assert page.count("it doesn't mention this skill") == 1
    assert page.count("quote could not be verified") == 1
    # Kubernetes is listed but never used
    assert '<span class="chip chip-unsupported">Kubernetes</span>' in page

    history = user.get("/history").get_data(as_text=True)
    assert "Report #1" in history
    assert history.count('<mark class="evidence">') == 1
    assert user.get("/report/1/pdf").data.startswith(b"%PDF")


def test_failed_analysis_is_not_saved(user, monkeypatch):
    page = analyse(user, monkeypatch, reply={"skills": []}).get_data(as_text=True)
    assert "answer couldn&#39;t be read" in page
    assert "No analyses yet" in user.get("/history").get_data(as_text=True)


def test_one_user_cannot_open_anothers_report(user, monkeypatch):
    analyse(user, monkeypatch)
    user.get("/logout")
    other = {"email": "ravi@example.com", "password": "second-password"}
    user.post("/signup", data=other)
    user.post("/login", data=other)
    response = user.get("/report/1/pdf")
    assert response.status_code == 302
    assert response.location == "/history"


def test_reports_saved_before_evidence_status_still_open(user, monkeypatch):
    analyse(user, monkeypatch)
    old = {"skill_evidence": [{"skill": "Flask", "evidence": "in Flask", "verified": True}]}
    with SessionLocal() as db:
        db.query(models.Reports).one().result = json.dumps(old)
        db.commit()
    assert '<mark class="evidence">"in Flask"</mark>' in user.get("/history").get_data(as_text=True)
