import json
from pathlib import Path

import pytest

import ai
from honesty import find_unsupported

ORIGINAL = (
    "Built 12 endpoints in PostgreSQL and Flask. "
    "Cut latency from 420 ms to 180 ms. Handled 40,000 transactions."
)


def test_facts_from_the_resume_are_not_flagged():
    # PostgreSQL is a SQL database, so saying "SQL" is fair
    assert find_unsupported(ORIGINAL, "Built 12 endpoints using SQL and Flask") == []


def test_new_numbers_and_tools_are_flagged():
    new = "Cut latency by 57% with Redis and Docker"
    assert find_unsupported(ORIGINAL, new) == ["number: 57%", "term: redis", "term: docker"]


def test_same_number_written_differently_is_not_flagged():
    assert find_unsupported(ORIGINAL, "Processed 40K transactions, up 12%") == ["number: 12%"]


def test_placeholders_are_allowed():
    assert find_unsupported(ORIGINAL, "Cut latency by [57%] for [N users]") == []


RESUME = """AARAV MEHTA
Software Engineer, Finlytics Pvt Ltd
- Built a payments service in Python (FastAPI) with charts in Chart.js.
B.Tech Computer Science
"""


@pytest.mark.parametrize("new, flags", [
    ("Led backend work at Google.", ["name: Google"]),
    ("Built services at Tata Motors’ Pune office", ["name: Tata Motors", "name: Pune"]),
    ("Moved reporting to Snowflake", ["term: snowflake"]),             # on the list of tools
    ("Moved services to CockroachDB and Pulumi", ["name: CockroachDB", "name: Pulumi"]),  # not on it
    ("PySpark jobs for payments", ["name: PySpark"]),
])
def test_invented_employers_and_unknown_tools_are_flagged(new, flags):
    assert find_unsupported(RESUME, new) == flags


@pytest.mark.parametrize("new", [
    "Engineered RESTful APIs in FastAPI at Finlytics",
    "Completed Intensive Backend Training With Modern Methods",
    "Built dashboards with Chart.js; Led code reviews",
    "Earned a Bachelor of Technology in Computer Science",
    "Joined in March. Built the service.",
])
def test_ordinary_capitals_are_not_flagged(new):
    assert find_unsupported(RESUME, new) == []


def test_every_line_of_a_resume_is_supported_by_that_resume():
    for path in sorted((Path(__file__).parent / "eval_resumes").glob("[0-9]*.txt")):
        resume = path.read_text(encoding="utf-8")
        assert find_unsupported(resume, resume) == [], path.name


def test_cover_letter_may_name_the_company_but_not_invent_an_employer(monkeypatch):
    letter = (
        "Dear Hiring Manager,\n\nI built a payments service in FastAPI at Finlytics Pvt Ltd, "
        "and before that I worked at Infosys. I'd like to join Acme Corp.\n\nSincerely,\nAarav Mehta"
    )
    monkeypatch.setattr(ai, "call_gemini", lambda prompt: json.dumps({"letter": letter}))
    result = ai.write_cover_letter(RESUME, "Backend Engineer", "Acme Corp", "")
    assert result["unsupported"] == ["name: Infosys"]
