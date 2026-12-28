"""Does the resume back up the skills it lists?"""
from pathlib import Path

import pytest

from ai import find_unsupported_skills
from honesty import mentions_skill
from privacy import redact_text


@pytest.mark.parametrize("skill, text", [
    ("Java", "Built a dashboard in JavaScript"),
    ("R", "Wrote reports for the sales team"),
    ("R", "Worked in the R&D team"),
    ("R", "R. Sharma"),
    ("C", "Built a game engine in C++"),
    ("C", "Built an inventory tool in C#"),
    ("Go", "Helped the team go live, and wrote the Go-to-market plan"),
    ("Git", "Built a digital library"),
    ("Spring Boot", "Internship, Spring 2024"),
    ("Java", "Internship, Spring 2024"),
])
def test_lookalikes_do_not_prove_a_skill(skill, text):
    assert not mentions_skill(text, skill)


@pytest.mark.parametrize("skill, text", [
    ("Java", "Fixed bugs in a Java Spring Boot application"),
    ("java", "Services: Java/Kotlin"),
    ("R", "Analysed survey data in R."),
    ("C++", "Built a game engine in C++"),
    ("C#", "Built an inventory tool in C#."),
    (".NET", "Maintained an ASP.NET site"),
    ("Go", "URL Shortener - Go, Redis"),
    ("Go", "Wrote a Golang service"),
    ("SQL", "Tuned PostgreSQL queries"),
    ("JavaScript", "Built a small React page"),
    ("Kubernetes", "Moved 14 services to k8s"),
    ("Docker", "Dockerized the billing service"),
    ("REST APIs", "Built a REST API for orders"),
    ("Machine Learning", "Built machine-learning models"),
])
def test_real_mentions_prove_a_skill(skill, text):
    assert mentions_skill(text, skill)


def test_skill_used_only_in_a_lookalike_word_is_reported():
    resume = (
        "EXPERIENCE\nBuilt a dashboard in JavaScript for the sales team.\n\n"
        "SKILLS\nJava, JavaScript, R"
    )
    assert find_unsupported_skills(resume) == ["Java", "R"]


def test_labels_and_other_separators_in_the_skills_section():
    resume = (
        "SKILLS\nLanguages: Python, Rust\nTools: Docker | .NET\n\n"
        "EXPERIENCE\nBuilt a Python service with Docker."
    )
    assert find_unsupported_skills(resume) == ["Rust", ".NET"]


@pytest.mark.parametrize("name, count", [
    ("01_strong_backend", 0),
    ("04_skills_list_only", 23),
    ("10_inflated_skills", 17),
])
def test_counts_quoted_in_the_paper_still_hold(name, count):
    path = Path(__file__).parent / "eval_resumes" / f"{name}.txt"
    resume = redact_text(path.read_text(encoding="utf-8"))[:8000]
    assert len(find_unsupported_skills(resume)) == count
