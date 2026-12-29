"""Mock interviews: which skills are asked about, and what counts as shown in an answer."""
import json

import pytest

import ai
import interview
import models
from db import SessionLocal
from test_app import analyse
from test_job_match import item

RESUME = ("EXPERIENCE\nBuilt 12 REST endpoints in Flask for an inventory dashboard.\n\n"
          "SKILLS\nFlask, Kubernetes")
JOB = "We need Flask, Kubernetes and Terraform."
ANSWER = "I built the stock page in Flask. I split the routes into blueprints. The team stopped using paper."


def need(skill, status, must=True, matched=""):
    return {"skill": skill, "status": status, "must": must, "matched": matched,
            "text": f"Know {skill}", "evidence": "" if status == "missing" else f"A line on {skill}"}


def question(status="proven", skill="Flask"):
    return {"skill": skill, "status": status, "points": [], "mistakes": [], "done": False,
            "turns": [{"question": f"How did you use {skill}?", "answer": ""}]}


def feedback(monkeypatch, follow_up="", mistakes=(), **quotes):
    """Make the AI return these quotes. A (quote, tip) pair sets the tip too."""
    points = {key: dict(zip(("quote", "tip"), q if isinstance(q, tuple) else (q, "")))
              for key, q in quotes.items()}
    reply = {"points": points, "mistakes": list(mistakes), "follow_up": follow_up}
    monkeypatch.setattr(ai, "call_gemini", lambda prompt: json.dumps(reply))


def answer(q, text=ANSWER):
    return interview.add_answer(q, text, RESUME, JOB)


def shown(q):
    return {p["key"]: p["quote"] for p in q["points"] if p["quote"]}


def test_skills_are_mixed_and_new_ones_come_first():
    needs = [need("A", "proven", must=False), need("B", "proven"), need("C", "claimed"),
             need("D", "claimed"), need("E", "missing"), need("F", "missing"), need("G", "proven")]
    assert [r["skill"] for r in interview.pick_skills(needs)] == ["B", "G", "C", "D", "E"]
    assert {"A", "F"} < {r["skill"] for r in interview.pick_skills(needs, ["B", "G", "E"])}
    # too few in two groups: the third fills up
    assert len(interview.pick_skills([need(s, "missing") for s in "ABCDEFG"])) == 5
    assert len(interview.pick_skills([need("A", "missing")])) == 1


@pytest.mark.parametrize("status, written, kept", [
    ("proven", "How did you design the Flask endpoints?", True),
    ("proven", "How did you scale Flask to 5000 users?", False),        # invented number
    ("proven", "How did you use Flask at Orbit Labs?", False),          # invented employer
    ("proven", "How did you design the endpoints?", False),             # doesn't name the skill
    ("proven", "Tell me about Flask.", False),                          # not a question
    ("claimed", "Can you tell me about a time you used Flask?", True),
    ("missing", "What do you know about Flask?", True),
    ("missing", "What went wrong when you deployed Flask?", False),     # never said they did
    ("missing", None, False),
])
def test_invented_questions_are_replaced(monkeypatch, status, written, kept):
    monkeypatch.setattr(ai, "call_gemini", lambda prompt: json.dumps(
        {"questions": ["junk", {"id": 0, "question": written}]}))
    [q] = interview.write_questions(RESUME, JOB, {"requirements": [need("Flask", status)]})["questions"]
    assert (q["turns"][0]["question"] == written) == kept
    assert "Flask" in q["turns"][0]["question"]


def test_a_choice_asks_about_the_one_in_the_resume(monkeypatch):
    monkeypatch.setattr(ai, "call_gemini", lambda prompt: "{}")
    match = {"requirements": [need("AWS or Azure", "claimed", matched="Azure")]}
    [q] = interview.write_questions(RESUME, JOB, match)["questions"]
    assert (q["skill"], q["asked_as"]) == ("Azure", "AWS or Azure")


def test_only_the_persons_own_words_count(monkeypatch):
    feedback(monkeypatch,
             example="I built the stock page in Flask",
             part="I built the stock page in Flask.",           # the same words again
             how="I cached every query in Redis",               # never said
             result="stopped paper")                            # too short to mean anything
    q = answer(question())
    assert shown(q) == {"example": "I built the stock page in Flask"}
    assert not q["done"]


@pytest.mark.parametrize("status, said, counts", [
    ("claimed", "I have never used Kubernetes at work", False),
    ("claimed", "I would use Kubernetes to run it", False),
    ("claimed", "I did not use an ORM there", True),
    ("missing", "I have never used Kubernetes at work", True),
])
def test_not_having_done_it_is_not_an_example(monkeypatch, status, said, counts):
    key = interview.points_for(status)[0][0]
    feedback(monkeypatch, **{key: said})
    assert bool(shown(answer(question(status, "Kubernetes"), said))) == counts


def test_special_hyphens_and_quote_marks_still_match(monkeypatch):
    feedback(monkeypatch, example="“I wrote an end\u2011to\u2011end test”")
    assert shown(answer(question(), "I wrote  an end-to-end\ntest"))


def test_tips_and_follow_ups_that_invent_facts_are_replaced(monkeypatch):
    feedback(monkeypatch, follow_up="How did you cut costs by 40%?",
             example=("", "Say which page you built."), result=("", "Say it cut load time by 40%."))
    q = answer(question())
    tips = {p["key"]: p["tip"] for p in q["points"]}
    assert tips["example"] == "Say which page you built."
    assert "40" not in tips["result"] and tips["result"]
    assert q["turns"][1]["question"] == "Can you give me one specific example of a time you used Flask?"


def test_one_follow_up_and_the_first_answer_still_counts(monkeypatch):
    feedback(monkeypatch, follow_up="What changed after that?", example="I built the stock page")
    first = answer(question())
    assert first["turns"][1]["question"] == "What changed after that?"
    feedback(monkeypatch, result="nobody lost an order")
    second = answer(first, "After that nobody lost an order.")
    assert shown(second) == {"example": "I built the stock page", "result": "nobody lost an order"}
    assert second["done"] and len(second["turns"]) == 2


def test_a_complete_answer_gets_no_follow_up(monkeypatch):
    feedback(monkeypatch, follow_up="Anything else?", example="the stock page in Flask",
             part="I built the stock page", how="split the routes into blueprints",
             result="The team stopped using paper")
    q = answer(question())
    assert q["done"] and len(q["turns"]) == 1


def test_mistakes_need_a_real_quote(monkeypatch):
    feedback(monkeypatch, mistakes=[
        {"quote": "Flask is a database", "why": "It is a framework."},
        {"quote": "split the routes into blueprints", "why": "Check this."}, "junk"])
    assert [m["why"] for m in answer(question())["mistakes"]] == ["Check this."]


def test_tools_missing_from_the_resume_are_pointed_out(monkeypatch):
    feedback(monkeypatch)
    q = answer(question(), "To express it simply, I used Flask with redis and Postgres.")
    assert sorted(q["new_tools"]) == ["Postgres", "redis"]


def test_an_answer_that_never_names_the_skill_is_pointed_out(monkeypatch):
    feedback(monkeypatch)
    assert answer(question("claimed", "Kubernetes"))["off_topic"]
    assert not answer(question())["off_topic"]


# ---- the pages ----

@pytest.fixture
def matched(user, monkeypatch):
    """A user with one saved match: Flask proven, Kubernetes claimed, Terraform missing."""
    analyse(user, monkeypatch)
    monkeypatch.setattr(ai, "call_gemini", lambda prompt: json.dumps({
        "job_title": "<b>Backend</b>",
        "requirements": [item(s, s) for s in ("Flask", "Kubernetes", "Terraform")]}))
    user.post("/report/1/match", data={"jd": JOB})
    return user


def start(client, monkeypatch):
    monkeypatch.setattr(ai, "call_gemini", lambda prompt: '{"questions": []}')
    return client.post("/match/1/interview")


def saved():
    with SessionLocal() as db:
        return [json.loads(i.questions) for i in db.query(models.Interview)]


def send(client, text=ANSWER, question=0, turn=1):
    return client.post("/interview/1/answer", data={"answer": text, "question": question, "turn": turn})


def page(client, path="/interview/1"):
    return client.get(path).get_data(as_text=True)


def test_a_whole_interview(matched, monkeypatch):
    assert "Practise interview" in page(matched, "/interviews")
    assert start(matched, monkeypatch).location == "/interview/1"
    assert "Question 1 of 3: Flask" in page(matched)

    feedback(monkeypatch, example="I built the stock page in Flask")
    assert send(matched, ANSWER + " Mail me at a@b.com").location == "/interview/1#feedback"
    html = page(matched)
    assert "1 of 4 points shown" in html and "Follow-up:" in html
    assert "a@b.com" not in html and "[EMAIL]" in html

    matched.post("/interview/1/skip", data={"question": 0, "turn": 2})
    assert "Question 2 of 3: Kubernetes" in page(matched)
    for number in (1, 2):
        matched.post("/interview/1/skip", data={"question": number, "turn": 1})
    html = page(matched)
    assert "<strong>1 of 3</strong> questions" in html and "<strong>1 of 4</strong> points" in html
    assert "<b>Backend" not in html
    assert "Finished" in page(matched, "/interviews")


def test_sending_twice_counts_once(matched, monkeypatch):
    start(matched, monkeypatch)
    feedback(monkeypatch)
    send(matched)
    monkeypatch.setattr(ai, "call_gemini", lambda prompt: pytest.fail("called the AI"))
    send(matched)
    assert len(saved()[0][0]["turns"]) == 2


@pytest.mark.parametrize("reply", ["not json", "[]", "{}", '{"points": 3}'])
def test_a_failed_check_keeps_the_typed_answer(matched, monkeypatch, reply):
    start(matched, monkeypatch)
    monkeypatch.setattr(ai, "call_gemini", lambda prompt: reply)
    html = send(matched).get_data(as_text=True)
    assert "couldn&#39;t be checked" in html and ANSWER in html
    assert saved()[0][0]["turns"][0]["answer"] == ""


def test_an_empty_answer_does_not_call_the_ai(matched, monkeypatch):
    start(matched, monkeypatch)
    monkeypatch.setattr(ai, "call_gemini", lambda prompt: pytest.fail("called the AI"))
    assert "Type an answer first" in send(matched, "  ").get_data(as_text=True)


def test_questions_that_could_not_be_written_are_not_saved(matched, monkeypatch):
    monkeypatch.setattr(ai, "call_gemini", lambda prompt: "not json")
    assert "answer couldn&#39;t be read" in matched.post("/match/1/interview").get_data(as_text=True)
    assert saved() == []


def test_interviews_are_private(matched, monkeypatch):
    start(matched, monkeypatch)
    before = saved()
    matched.get("/logout")
    for path in ("/interviews", "/interview/1"):
        assert matched.get(path).location == "/login"
    other = {"email": "ravi@example.com", "password": "second-password"}
    matched.post("/signup", data=other)
    matched.post("/login", data=other)
    assert matched.get("/interview/1").location == "/interviews"
    for path in ("/match/1/interview", "/interview/1/answer", "/interview/1/skip", "/interview/1/delete"):
        assert matched.post(path, data={"answer": "x", "question": 0, "turn": 1}).location == "/interviews"
    assert "Backend" not in page(matched, "/interviews")
    assert saved() == before


@pytest.mark.parametrize("path, data", [
    ("/interview/1/delete", {}),
    ("/match/1/delete", {}),
    ("/delete/1", {}),
    ("/privacy/delete-reports", {}),
    ("/privacy/delete-account", {"password": "first-password"}),
])
def test_interviews_go_when_what_they_belong_to_goes(matched, monkeypatch, path, data):
    start(matched, monkeypatch)
    matched.post(path, data=data)
    assert saved() == []
