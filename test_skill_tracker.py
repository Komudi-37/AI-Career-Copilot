"""Are the gaps from saved job matches followed until a resume proves them?"""
import json

import pytest

import ai
from job_match import check_requirements
from skill_tracker import track_skills
from test_app import analyse
from test_job_match import item

OLD = """EXPERIENCE
- Built an API in Flask.

SKILLS
Flask, Docker"""
NEW = """EXPERIENCE
- Built an API in Flask.
- Packaged the API with Docker.

SKILLS
Flask, Docker, Kubernetes"""


def saved(match_id, resume, job, *items, report_id=1, title="Backend Developer"):
    """A saved match, in the shape app.py loads it."""
    results, _ = check_requirements(resume, job, list(items))
    return {"id": match_id, "report_id": report_id, "job_title": title, "job_text": job,
            "result": {"requirements": results}}


JOB = "Flask\nDocker\nKubernetes\nTerraform"
ITEMS = [item(line, line) for line in JOB.splitlines()]


def statuses(tracked):
    return {t["skill"]: t["status"] for t in tracked}


def test_gaps_close_when_the_resume_proves_them():
    matches = [saved(1, OLD, JOB, *ITEMS)]
    # Flask was proven from the start, so it is not tracked
    assert statuses(track_skills(OLD, matches)) == {
        "Docker": "claimed", "Kubernetes": "missing", "Terraform": "missing"}

    tracked = {t["skill"]: t for t in track_skills(NEW, matches)}
    assert statuses(tracked.values()) == {
        "Docker": "proven", "Kubernetes": "claimed", "Terraform": "missing"}
    assert tracked["Docker"]["evidence"] == "Packaged the API with Docker."
    assert tracked["Docker"]["was"] == {"status": "claimed", "report_id": 1}
    assert tracked["Kubernetes"]["was"] == {"status": "missing", "report_id": 1}
    assert tracked["Terraform"]["was"] is None


def test_a_skill_the_chosen_resume_lost_is_a_gap():
    [lost] = track_skills("SKILLS\nPython", [saved(1, OLD, "Flask", item("Flask", "Flask"))])
    assert (lost["skill"], lost["status"], lost["was"]) == ("Flask", "missing", None)


def test_the_same_post_checked_twice_is_one_job():
    matches = [saved(2, NEW, JOB, *ITEMS, report_id=2), saved(1, OLD, JOB, *ITEMS)]   # newest first
    terraform = next(t for t in track_skills(NEW, matches) if t["skill"] == "Terraform")
    assert [job["match_id"] for job in terraform["jobs"]] == [2]


def test_other_names_for_a_skill_are_joined_and_the_most_wanted_comes_first():
    matches = [
        saved(1, OLD, "Azure\nPostgres\nGraphQL APIs", item("Azure", "Azure"), item("Postgres", "Postgres"),
              item("GraphQL APIs", "GraphQL APIs", importance="nice")),
        saved(2, OLD, "PostgreSQL\nGraphQL API", item("PostgreSQL", "PostgreSQL"),
              item("GraphQL API", "GraphQL API", importance="nice")),
    ]
    assert [(t["skill"], len(t["jobs"]), t["must"]) for t in track_skills(OLD, matches)] == [
        ("Postgres", 2, 2), ("Azure", 1, 1), ("GraphQL APIs", 2, 0)]


def test_one_skill_closes_a_choice():
    job = "Docker, Azure or GCP"
    matches = [saved(1, "SKILLS\nPython", job, item(job, "Docker", "Azure", "GCP"))]
    [choice] = track_skills(NEW, matches)
    assert (choice["skill"], choice["status"], choice["matched"]) == (
        "Docker or Azure or GCP", "proven", "Docker")


def test_a_saved_quote_still_proves_a_skill_that_is_worded_differently():
    job = "REST API design"
    resume = "EXPERIENCE\n- Developed 12 REST endpoints."
    ask = item(job, job, evidence="Developed 12 REST endpoints")
    matches = [saved(1, OLD, job, item(job, job)), saved(2, resume, job, ask)]
    assert statuses(track_skills(resume, matches)) == {job: "proven"}
    assert statuses(track_skills(OLD, matches)) == {job: "missing"}   # that line isn't in this one


def test_page_follows_the_newest_resume(user, monkeypatch):
    assert "Analyse a resume" in user.get("/skills").get_data(as_text=True)
    analyse(user, monkeypatch)                       # Kubernetes is only in the skills list
    assert 'href="/report/1/match"' in user.get("/skills").get_data(as_text=True)

    reply = {"job_title": "<b>Dev</b>", "requirements": [
        item("Flask", "Flask"), item("Kubernetes", "Kubernetes")]}
    monkeypatch.setattr(ai, "call_gemini", lambda prompt: json.dumps(reply))
    page = user.post("/report/1/match", data={"jd": "Flask, Kubernetes"}, follow_redirects=True)
    assert "Track these skills" in page.get_data(as_text=True)
    page = user.get("/skills").get_data(as_text=True)
    assert "<strong>0 of 1</strong>" in page and "Claimed only (1)" in page
    assert "&lt;b&gt;Dev" in page and "<b>Dev" not in page

    monkeypatch.setattr("test_app.RESUME", "EXPERIENCE\n- Ran the shop on Kubernetes.")
    analyse(user, monkeypatch)
    monkeypatch.setattr(ai, "call_gemini", lambda prompt: pytest.fail("called the AI"))
    page = user.get("/skills").get_data(as_text=True)
    assert "Now proven (1)" in page and "only claimed in report #1" in page
    assert "Missing (1)" in page                     # Flask is gone from the new resume
    assert "Claimed only (1)" in user.get("/skills?report=1").get_data(as_text=True)


def test_tracker_is_private(user, monkeypatch):
    analyse(user, monkeypatch)
    reply = {"job_title": "Dev", "requirements": [item("Docker", "Docker")]}
    monkeypatch.setattr(ai, "call_gemini", lambda prompt: json.dumps(reply))
    user.post("/report/1/match", data={"jd": "Docker"})
    user.get("/logout")
    assert user.get("/skills").location == "/login"
    other = {"email": "ravi@example.com", "password": "second-password"}
    user.post("/signup", data=other)
    user.post("/login", data=other)
    page = user.get("/skills?report=1").get_data(as_text=True)
    assert "No skills to track yet" in page and "Docker" not in page
