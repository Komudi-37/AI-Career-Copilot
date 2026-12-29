"""The first things a new user meets: sign-up, clear errors, and a result page that is safe to refresh."""
import ai
import pytest
from test_app import RESUME, analyse


def test_sign_up_says_the_real_rule_and_keeps_the_email(client):
    assert "8+ characters" in client.get("/signup").get_data(as_text=True)
    page = client.post("/signup", data={"email": "asha@example.com", "password": "short"}).get_data(as_text=True)
    assert 'value="asha@example.com"' in page


def test_sign_up_confirms_the_account(client):
    page = client.post("/signup", data={"email": "asha@example.com", "password": "long-enough"},
                       follow_redirects=True).get_data(as_text=True)
    assert "Your account is ready" in page


def test_an_email_too_long_for_the_database_is_refused(client):
    page = client.post("/signup", data={"email": "a" * 100 + "@example.com", "password": "long-enough"})
    assert "Enter a valid email address" in page.get_data(as_text=True)


def test_refreshing_a_result_does_not_run_it_again(user, monkeypatch):
    analyse(user, monkeypatch)
    response = user.post("/dashboard", data={"resume": RESUME, "role": "Backend Engineer"})
    assert response.location == "/dashboard?report=2#result"
    monkeypatch.setattr(ai, "call_gemini", lambda prompt: pytest.fail("called the AI"))
    page = user.get("/dashboard?report=2").get_data(as_text=True)
    assert "64/100" in page
    for action in ("pdf", "improve", "match", "cover", "roles"):
        assert f"/report/2/{action}" in page


def test_a_result_opens_only_for_its_owner(user, monkeypatch):
    analyse(user, monkeypatch)
    user.get("/logout")
    other = {"email": "ravi@example.com", "password": "other-password"}
    user.post("/signup", data=other)
    user.post("/login", data=other)
    assert "64/100" not in user.get("/dashboard?report=1").get_data(as_text=True)
    assert user.get("/dashboard?report=nonsense").status_code == 200


def test_ai_errors_are_plain_and_keep_what_was_typed(user, monkeypatch):
    def busy(prompt):
        raise Exception('429: {"error":{"message":"Rate limit reached for org_123"}}')

    monkeypatch.setattr(ai, "call_gemini", busy)
    page = user.post("/dashboard", data={"resume": RESUME, "role": "Backend Engineer"}).get_data(as_text=True)
    assert "The AI is busy right now" in page
    assert "org_123" not in page
    assert 'value="Backend Engineer"' in page
    assert RESUME.splitlines()[0] in page


@pytest.mark.parametrize("error, message", [
    (ai.requests.exceptions.ReadTimeout("x"), "took too long"),
    (ai.requests.exceptions.ConnectionError("x"), "couldn't be reached"),
    (Exception("401: {}"), "isn't set up correctly"),
    (Exception("503: {}"), "has a problem"),
    (ValueError("Expecting value"), "couldn't be read"),
])
def test_every_ai_error_has_a_plain_message(error, message):
    assert message in ai.friendly_error(error)


def test_a_blank_role_is_refused(user):
    page = user.post("/dashboard", data={"resume": RESUME, "role": "   "}).get_data(as_text=True)
    assert "Enter the role" in page


def test_unknown_pages_use_the_app_design(user):
    response = user.get("/nope")
    assert response.status_code == 404
    assert "This page doesn&#39;t exist" in response.get_data(as_text=True)
    assert user.get("/report/1/improve").status_code == 405
