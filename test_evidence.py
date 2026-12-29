"""Does a quote from the resume really prove the skill next to it?"""
import pytest

from ai import find_unsupported_skills, verify_evidence

RESUME = """SKILLS
Python, Kubernetes
Work Experience
Built an API in Flask for the orders team.
Developed 12 REST endpoints.
Shipped Docker images.
"""


@pytest.mark.parametrize("skill, quote, status", [
    ("Flask", "Built an API in Flask", "proven"),
    ("Python", "Built an API in Flask", "proven"),            # Flask is a Python tool
    ("REST API design", "Developed 12 REST endpoints", "proven"),
    ("Kubernetes", "Built an API in Flask", "not_named"),
    ("Docker/Kubernetes", "Shipped Docker images", "not_named"),
    ("Kubernetes", "Python, Kubernetes", "skills_list"),
    ("Kubernetes", "Ran Kubernetes in production", "not_found"),
    ("Kubernetes", "", "not_found"),
])
def test_what_a_quote_proves(skill, quote, status):
    [item] = verify_evidence(RESUME, [{"skill": skill, "evidence": quote}])
    assert item["status"] == status
    # "verified" keeps the meaning used in the paper: the quote exists in the resume
    assert item["verified"] == (status != "not_found")


def test_heading_without_a_blank_line_ends_the_skills_section():
    assert find_unsupported_skills(RESUME) == ["Kubernetes"]


def test_bad_items_from_the_model_are_ignored():
    assert verify_evidence(RESUME, ["Flask", None]) == []
    assert verify_evidence(RESUME, None) == []


def test_labels_in_a_skills_table_are_not_skills():
    resume = "Skills\nLanguages\nPython, SQL\nFrameworks & Libraries\nFlask\nWeb Technologies\nHTML\nTools\nDocker"
    assert find_unsupported_skills(resume) == ["Python", "SQL", "Flask", "HTML", "Docker"]
