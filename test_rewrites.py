"""Rewrites must not claim more than the resume, and roles must not credit unproven skills."""
import json
from pathlib import Path

import pytest

import ai
import models
from db import SessionLocal
from honesty import without_skills
from rewrite_check import find_stretches, unbracket_numbers

RESUME = """Riya Kapoor
Bhopal, Madhya Pradesh | [EMAIL] | [PHONE]
Summary
Backend developer with 1 year of experience, keen on AWS and clean code.
Work Experience
Backend Intern, Lakeview Softworks | Jan 2026 - Jun 2026
Built 8 REST API endpoints in Flask for an order tracking app used by 40 staff.
Wrote MySQL queries for a weekly sales report, cutting its run time from 50 to 12 seconds.
Added 35 tests with pytest and fixed 14 bugs before release.
Projects
Hostel Complaint Portal | Aug 2025 - Nov 2025
Developed the complaint form and status page in JavaScript and HTML.
Used Git branches and pull requests with a team of 3 students.
Skills
Languages
Python, JavaScript, SQL
Frameworks
Flask, Django
Tools
Git, Docker, pytest, MySQL
"""
SUMMARY, _, _, API, QUERIES, TESTS, _, _, FORM, GIT = RESUME.splitlines()[3:13]


# These are real answers from the live app
@pytest.mark.parametrize("original, improved, expected", [
    (f"Summary {SUMMARY}",
     "Delivered robust backend solutions for 1 year, leveraging AWS services and enforcing clean code standards.",
     ["adds “leveraging”", "drops “keen on”"]),
    (API, "Engineered 8 scalable Flask REST API endpoints for an order tracking system serving 40 internal users.",
     ["adds “scalable”"]),
    (FORM, "Implemented a full‑stack complaint submission and status interface using JavaScript, HTML, "
           "and Flask backend integration.",
     ["adds “full-stack”", "adds “Flask” from another line"]),
    (TESTS, "Created 35 automated pytest suites and resolved 14 critical bugs, improving release stability.",
     ["adds “suites”", "adds “critical”", "adds “stability”"]),
    (GIT, "Managed Git branching strategy and conducted pull‑request code reviews within a 3‑member team.",
     ["adds “Managed”", "adds “code reviews”"]),
    # every word is in the line, but the claim is bigger
    (SUMMARY, "Backend developer with 1 year of experience in AWS and clean code.", ["drops “keen on”"]),
    (TESTS, "Added 40 tests with pytest and fixed 14 bugs before release.", ["adds “40” from another line"]),
    ("Led the complaint form work.", "Led the complaint form work.",
     ["the Before line is not word for word in your resume"]),
])
def test_bigger_claims_are_reported(original, improved, expected):
    notes = find_stretches(RESUME, original, improved)
    assert set(expected) <= set(notes)


@pytest.mark.parametrize("original, improved", [
    (SUMMARY, "Backend developer with 1 year of experience and an interest in AWS and clean code."),
    (API, "Developed 8 RESTful Flask API endpoints for an order-tracking application used by 40 employees."),
    (QUERIES, "Reduced weekly sales report runtime from 50 to 12 seconds by writing MySQL queries."),
    (FORM, "Built the complaint form and status page of a hostel complaint portal with JavaScript and HTML."),
    (TESTS, "Wrote 35 pytest tests and resolved 14 bugs before release."),
    (GIT, "Collaborated with a team of three students using Git branches and pull requests."),
    (GIT, "Used Git branches and [N] pull requests with a team of 3 students."),
])
def test_honest_rewording_is_not_reported(original, improved):
    assert find_stretches(RESUME, original, improved) == []


def test_every_resume_line_passes_against_itself():
    for path in sorted((Path(__file__).parent / "eval_resumes").glob("[0-9]*.txt")):
        resume = path.read_text(encoding="utf-8")
        for line in filter(str.strip, resume.splitlines()):
            assert find_stretches(resume, line, line) == [], f"{path.name}: {line}"


def _fake_ai(monkeypatch, *replies):
    prompts, replies = [], list(replies)

    def reply(prompt):
        prompts.append(prompt)
        answer = replies.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return json.dumps(answer)

    monkeypatch.setattr(ai, "call_gemini", reply)
    return prompts


BAD = {"original": TESTS, "improved": "Created 35 automated pytest suites.", "why": "w"}
GOOD = {"original": GIT, "improved": "Used Git branches and pull requests in a team of 3 students.", "why": "w"}


def test_only_failed_rewrites_are_tried_again(monkeypatch):
    fixed = "Wrote 35 pytest tests and fixed 14 bugs before release."
    prompts = _fake_ai(monkeypatch, {"rewrites": [GOOD, BAD]},
                       {"rewrites": [{"id": 0, "improved": fixed, "why": "Shorter."}]})
    tips = ai.improve_resume(RESUME, "Backend Developer")
    assert [rw["improved"] for rw in tips["rewrites"]] == [GOOD["improved"], fixed]
    assert tips["stretched_count"] == 0
    assert len(prompts) == 2 and TESTS in prompts[1] and GIT not in prompts[1]


def test_good_rewrites_need_no_second_call(monkeypatch):
    prompts = _fake_ai(monkeypatch, {"rewrites": [GOOD]})
    assert ai.improve_resume(RESUME, "Backend Developer")["stretched_count"] == 0
    assert len(prompts) == 1


@pytest.mark.parametrize("second", [
    RuntimeError("rate limit"),
    {"rewrites": [{"id": 0, "improved": "Led 90 automated robust Kubernetes suites.", "why": ""}]},
    {"rewrites": [{"id": 7, "improved": "x"}, "nonsense"]},
])
def test_a_failed_second_try_keeps_the_first_answer_and_its_warning(monkeypatch, second):
    _fake_ai(monkeypatch, {"rewrites": [BAD]}, second)
    [rw] = ai.improve_resume(RESUME, "Backend Developer")["rewrites"]
    assert rw["improved"] == BAD["improved"]
    assert "adds “suites”" in rw["stretched"]


def test_roles_never_see_unproven_skills(monkeypatch):
    prompts = _fake_ai(monkeypatch, {"roles": [{"title": "Backend Engineer", "fit_score": 70, "why": "w"}]})
    data = ai.find_best_roles(RESUME)
    assert data["not_counted"] == ["Django", "Docker"]
    sent = prompts[0].split("Resume:")[1]
    assert "Docker" not in sent and "Django" not in sent
    assert "Git, pytest, MySQL" in sent and TESTS in sent


def test_removing_a_skill_leaves_longer_names_alone():
    text = "R, Java, JavaScript, C\nR&D intern"
    assert without_skills(text, ["R", "Java", "C"]) == "JavaScript\nR&D intern"


def test_pages_show_the_warnings(user, monkeypatch):
    db = SessionLocal()
    owner = db.query(models.User).first()
    report = models.Reports(user_id=owner.id, resume_text=RESUME, goal="Backend", result="{}")
    db.add(report)
    db.commit()
    report_id = report.id
    db.close()

    _fake_ai(monkeypatch, {"rewrites": [GOOD, BAD]}, RuntimeError("rate limit"),
             {"roles": [{"title": "Backend Engineer", "fit_score": 70, "why": "w"}]})
    page = user.post(f"/report/{report_id}/improve").get_data(as_text=True)
    assert page.count("Differs from your resume") == 1
    assert page.count("No added claims or lost numbers found") == 1
    page = " ".join(user.post(f"/report/{report_id}/roles").get_data(as_text=True).split())
    assert "Not counted in these scores:</strong> Django, Docker." in page


# These are real answers from the live app too
@pytest.mark.parametrize("original, improved, dropped", [
    (API, "Implemented REST API endpoints in Flask for an order tracking app used by [40] staff.", ["8"]),
    (TESTS, "Added tests with pytest and resolved bugs before release.", ["35", "14"]),
    (QUERIES, "Created MySQL queries for a weekly sales report, reducing its run time from [50] to [12] seconds.", []),
    (GIT, "Used Git branches and pull requests with a team of three students.", []),
])
def test_lost_numbers_are_reported(original, improved, dropped):
    notes = find_stretches(RESUME, original, unbracket_numbers(original, improved))
    assert notes == [f"drops the number “{n}”" for n in dropped]


def test_only_real_numbers_lose_their_brackets():
    text = "Cut time from [50] to [12] seconds, saving [X%] for [90] people"
    assert unbracket_numbers(QUERIES, text) == "Cut time from 50 to 12 seconds, saving [X%] for [90] people"


def test_a_rewrite_that_lost_its_numbers_is_tried_again(monkeypatch):
    bad = {"original": TESTS, "improved": "Added tests with pytest and resolved bugs before release.", "why": "w"}
    fixed = "Wrote [35] pytest tests and resolved [14] bugs before release."
    prompts = _fake_ai(monkeypatch, {"rewrites": [bad]}, {"rewrites": [{"id": 0, "improved": fixed, "why": "w"}]})
    [rw] = ai.improve_resume(RESUME, "Backend Developer")["rewrites"]
    assert rw["improved"] == "Wrote 35 pytest tests and resolved 14 bugs before release."
    assert rw["stretched"] == [] and "drops the number" in prompts[1]


def test_keywords_leave_out_what_the_resume_already_names(monkeypatch):
    _fake_ai(monkeypatch, {"rewrites": [], "keywords": [
        "AWS", "REST", "Flask", "MySQL", "pytest", "Git", "Docker", "SQL", "Redis", "CI/CD", None]})
    assert ai.improve_resume(RESUME, "Backend Developer")["keywords"] == ["Redis", "CI/CD"]
