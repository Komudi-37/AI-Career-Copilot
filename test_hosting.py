"""What the app needs once strangers can reach it. The hosting setup itself is in render.yaml."""
from io import BytesIO
import ssl
import zipfile

import pytest

import ai
import app as app_module
from db import connection_settings
from resume_files import ResumeFileError, read_resume
from test_app import RESUME


@pytest.fixture
def limits(client):
    """Rate limits on, starting from zero."""
    app_module.limiter.enabled = True
    app_module.limiter.reset()
    yield
    app_module.limiter.reset()
    app_module.limiter.enabled = False


def try_logins(client, count, **headers):
    for _ in range(count):
        response = client.post("/login", data={"email": "a@example.com", "password": "wrong"},
                               headers={k.replace("_", "-"): v for k, v in headers.items()})
    return response.status_code


def test_on_render_each_visitor_has_their_own_limit(client, limits, monkeypatch):
    monkeypatch.setenv("RENDER", "true")
    assert try_logins(client, 11, CF_Connecting_IP="203.0.113.1") == 429
    assert try_logins(client, 1, CF_Connecting_IP="203.0.113.2") == 200


def test_elsewhere_the_header_is_ignored(client, limits):
    try_logins(client, 10, CF_Connecting_IP="203.0.113.1")
    assert try_logins(client, 1, CF_Connecting_IP="203.0.113.2") == 429


def test_the_daily_ai_limit_covers_every_ai_button(user, limits, monkeypatch):
    monkeypatch.setattr(ai, "call_gemini", lambda prompt: "{}")
    monkeypatch.setattr(app_module.limiter.limiter, "hit", _allow_only(2, app_module.limiter.limiter.hit))
    form = {"resume": RESUME, "role": "Backend Engineer"}
    assert user.post("/dashboard", data=form).status_code == 200
    assert user.post("/report/99/match", data={"jd": "x"}).status_code == 302
    page = user.post("/report/99/improve")
    assert page.status_code == 429
    assert "used all your AI checks for today" in page.get_data(as_text=True)
    assert user.get("/dashboard").status_code == 200


def _allow_only(allowed, real_hit):
    """Count the shared daily limit against `allowed` instead of the 1000 used in tests."""
    used = []

    def hit(item, *identifiers, cost=1):
        if "ai" not in identifiers:
            return real_hit(item, *identifiers, cost=cost)
        used.append(cost)
        return sum(used) <= allowed
    return hit


def test_a_used_up_daily_ai_allowance_is_explained():
    error = Exception("429: Rate limit reached on requests per day (RPD): Limit 100, Used 100")
    assert "limit for today" in ai.friendly_error(error)


def test_tidb_is_always_reached_over_checked_tls():
    url, args = connection_settings(
        "mysql+pymysql://u:p%40ss@gateway01.example.tidbcloud.com:4000/test?ssl_ca=C:\\isrg.pem&charset=utf8mb4")
    assert dict(url.query) == {"charset": "utf8mb4"}
    assert url.password == "p@ss"
    assert args["ssl"].verify_mode == ssl.CERT_REQUIRED and args["ssl"].check_hostname


def test_other_databases_keep_their_own_settings():
    assert connection_settings("sqlite:///x.db")[1] == {}


def test_a_docx_that_unpacks_to_a_huge_size_is_refused():
    buf = BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("word/document.xml", b"0" * (51 * 1024 * 1024))
    buf.seek(0)
    with pytest.raises(ResumeFileError, match="too large"):
        read_resume(buf, "resume.docx")


def test_the_privacy_page_can_be_read_before_signing_up(client):
    page = client.get("/privacy").get_data(as_text=True)
    assert "What we store" in page
    assert "delete-account" not in page


def test_the_host_can_check_the_app(client):
    assert client.get("/healthz").data == b"ok"
