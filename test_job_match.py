"""Is each requirement of a job post proven, only claimed, or missing?"""
import json

import pytest

import ai
import models
from db import SessionLocal
from job_match import check_requirements, check_skill, match_job, split_claims
from privacy import redact_text
from test_app import analyse

RESUME = """ASHA RAO
Cloud Developer | Terraform

Summary
Backend developer who loves Kafka.

Key Skills

Python, Kubernetes
AWS

Work Experience
Backend Intern, Orbit Labs
- Built an API in Flask for the orders team.
- Developed 12 REST endpoints.
Technologies: MySQL, Docker

Education
B.Tech Computer Science
"""


@pytest.mark.parametrize("skill, quote, status", [
    ("Flask", "Built an API in Flask", "proven"),
    ("Flask", "", "proven"),                              # found without the AI's help
    ("REST APIs", "Developed 12 REST endpoints", "proven"),
    ("Docker", "", "proven"),                             # a project's own list of tools
    ("SQL", "", "proven"),                                # MySQL is a kind of SQL
    ("Kubernetes", "Python, Kubernetes", "claimed"),      # skills list
    ("AWS", "", "claimed"),                               # skills list, on its own line
    ("Kafka", "Backend developer who loves Kafka", "claimed"),   # summary
    ("Terraform", "", "claimed"),                         # headline under the name
    ("Azure", "", "missing"),
    ("Azure", "Ran Azure in production", "missing"),      # invented quote
    ("Azure", "Built an API in Flask", "missing"),        # real quote, wrong skill
    ("Java", "", "missing"),
])
def test_status_of_a_skill(skill, quote, status):
    assert check_skill(RESUME, skill, quote)[0] == status


def test_the_bullet_is_shown_as_proof():
    assert check_skill(RESUME, "Flask")[1] == "Built an API in Flask for the orders team."


def test_resume_without_headings_can_still_prove_skills():
    claims, proof = split_claims("I built a shop in Django.\nSkills: Python, Go")
    assert proof == ["I built a shop in Django."]
    assert claims == ["Skills: Python, Go"]


def test_a_github_link_does_not_show_git():
    resume = "ASHA RAO\nGitHub: [LINK]\n\nProjects\n- Shop app, GitHub - [LINK]\n\nSkills\nPython"
    assert check_skill(resume, "Git") == ("missing", "")


def item(text, *skills, **extra):
    return {"text": text, "skills": list(skills), "importance": "must", "evidence": "", **extra}


def test_one_skill_is_enough_only_when_the_post_offers_a_choice():
    job = "Azure, Docker or GCP\nFlask and Azure"
    results, _ = check_requirements(RESUME, job, [
        item("Azure, Docker or GCP", "Azure", "Docker", "GCP"),
        item("Flask and Azure", "Flask", "Azure"),
    ])
    assert [(r["skill"], r["status"], r["matched"]) for r in results] == [
        ("Azure or Docker or GCP", "proven", "Docker"),
        ("Flask", "proven", ""),
        ("Azure", "missing", ""),
    ]


def test_requirements_the_post_never_mentions_are_dropped():
    job = "You must know Flask."
    results, other = check_requirements(RESUME, job, [
        item("Expert in Rust", "Rust"),
        item("A PhD in physics"),
        item("Strong Flask knowledge", "Flask"),       # paraphrased, so the real line is used
        item("know Flask", "Flask"),                   # the same skill again
        item("know Flask", "Kubernetes"),              # a skill that line doesn't name
        "junk", {"skills": "Flask"},
    ])
    assert [(r["skill"], r["text"]) for r in results] == [("Flask", "You must know Flask.")]
    assert other == []


def test_years_and_degrees_are_left_to_the_person():
    job = "3+ years of Flask\nBachelor's degree"
    results, other = check_requirements(RESUME, job, [
        item("Bachelor’s degree"), item("3+ years of Flask", "Flask"),
    ])
    assert results[0]["years"] == "3+ years"
    assert other == [{"text": "Bachelor's degree", "must": True}]


def test_must_haves_come_first():
    results, _ = check_requirements(RESUME, "Flask is a plus. Docker needed.", [
        item("Flask is a plus", "Flask", importance="nice"), item("Docker needed", "Docker"),
    ])
    assert [(r["skill"], r["must"]) for r in results] == [("Docker", True), ("Flask", False)]


def test_bad_replies_give_an_error(monkeypatch):
    for reply in ("not json", "{}", '{"requirements": "none"}'):
        monkeypatch.setattr(ai, "call_gemini", lambda prompt: reply)
        assert match_job(RESUME, "Flask developer")["error"]


def test_dotnet_names_are_not_removed_as_links():
    assert redact_text("Built ASP.NET pages") == "Built ASP.NET pages"


def test_match_page(user, monkeypatch):
    assert '/report/1/match' in analyse(user, monkeypatch).get_data(as_text=True)
    assert '/report/1/match' in user.get("/history").get_data(as_text=True)
    assert user.get("/report/1/match").status_code == 200

    prompts = []

    def reply(prompt):
        prompts.append(prompt)
        return json.dumps({"job_title": "<b>Backend</b>", "requirements": [
            item("Flask", "Flask"), item("Kubernetes", "Kubernetes"), item("Terraform", "Terraform"),
        ]})

    monkeypatch.setattr(ai, "call_gemini", reply)
    job = "We need Flask, Kubernetes and Terraform. Write to hr@example.com"
    page = user.post("/report/1/match", data={"jd": job}, follow_redirects=True).get_data(as_text=True)
    assert "<strong>1 of 3</strong>" in page
    assert page.count('<mark class="evidence">') == 1
    assert "✓ Proven (1)" in page and "? Claimed only (1)" in page and "✕ Missing (1)" in page
    assert "&lt;b&gt;Backend" in page
    assert "hr@example.com" not in prompts[0]


def test_empty_job_post_does_not_call_the_ai(user, monkeypatch):
    analyse(user, monkeypatch)
    monkeypatch.setattr(ai, "call_gemini", lambda prompt: pytest.fail("called the AI"))
    assert "Paste the job post first." in user.post("/report/1/match", data={"jd": " "}).get_data(as_text=True)


def test_match_is_private(user, monkeypatch):
    analyse(user, monkeypatch)
    user.get("/logout")
    assert user.get("/report/1/match").location == "/login"
    other = {"email": "ravi@example.com", "password": "second-password"}
    user.post("/signup", data=other)
    user.post("/login", data=other)
    assert user.post("/report/1/match", data={"jd": "Flask"}).location == "/history"


def match(client, monkeypatch, title="Backend Developer", job="We need Flask. Write to hr@example.com"):
    reply = {"job_title": title, "requirements": [item("Flask", "Flask")]}
    monkeypatch.setattr(ai, "call_gemini", lambda prompt: json.dumps(reply))
    return client.post("/report/1/match", data={"jd": job})


def saved():
    with SessionLocal() as db:
        return db.query(models.JobMatch).order_by(models.JobMatch.id).all()


def test_match_is_saved_and_opens_without_the_ai(user, monkeypatch):
    analyse(user, monkeypatch)
    assert match(user, monkeypatch).location == "/match/1"
    match(user, monkeypatch, title="")
    assert "hr@example.com" not in saved()[0].job_text

    monkeypatch.setattr(ai, "call_gemini", lambda prompt: pytest.fail("called the AI"))
    page = user.get("/match/1").get_data(as_text=True)
    assert "<strong>1 of 1</strong>" in page and "We need Flask." in page
    for path in ("/history", "/report/1/match"):
        page = user.get(path).get_data(as_text=True)
        assert '<a href="/match/1">Backend Developer</a>' in page
        assert '<a href="/match/2">Untitled job</a>' in page


def test_failed_match_is_not_saved(user, monkeypatch):
    analyse(user, monkeypatch)
    monkeypatch.setattr(ai, "call_gemini", lambda prompt: "not json")
    assert "answer couldn&#39;t be read" in user.post("/report/1/match", data={"jd": "Flask"}).get_data(as_text=True)
    assert saved() == []


def test_result_is_still_shown_when_saving_fails(user, monkeypatch):
    analyse(user, monkeypatch)
    models.JobMatch.__table__.drop(SessionLocal().get_bind())
    monkeypatch.setattr("app._saved_matches", lambda *args: [])
    page = match(user, monkeypatch).get_data(as_text=True)
    assert "couldn't be saved" in page and "<strong>1 of 1</strong>" in page


def test_only_the_owner_can_open_or_delete_a_saved_match(user, monkeypatch):
    analyse(user, monkeypatch)
    match(user, monkeypatch)
    user.get("/logout")
    assert user.get("/match/1").location == "/login"
    assert user.post("/match/1/delete").location == "/login"
    other = {"email": "ravi@example.com", "password": "second-password"}
    user.post("/signup", data=other)
    user.post("/login", data=other)
    assert user.get("/match/1").location == "/history"
    assert user.post("/match/1/delete").location == "/history"
    user.post("/delete/1")
    user.post("/privacy/delete-reports")
    assert len(saved()) == 1


def test_deleting_one_match_keeps_the_others(user, monkeypatch):
    analyse(user, monkeypatch)
    match(user, monkeypatch)
    match(user, monkeypatch)
    assert user.post("/match/1/delete").location == "/report/1/match"
    assert [m.id for m in saved()] == [2]


@pytest.mark.parametrize("path, data", [
    ("/delete/1", {}),
    ("/privacy/delete-reports", {}),
    ("/privacy/delete-account", {"password": "first-password"}),
])
def test_matches_go_when_their_report_goes(user, monkeypatch, path, data):
    analyse(user, monkeypatch)
    match(user, monkeypatch)
    user.post(path, data=data)
    assert saved() == []
    with SessionLocal() as db:
        assert db.query(models.Reports).count() == 0
