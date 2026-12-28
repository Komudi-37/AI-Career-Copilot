"""Password reset, and what happens to logins that are already open."""
import re

import pytest

import app as app_module
import mailer
import models
from db import SessionLocal

EMAIL = "asha@example.com"


@pytest.fixture
def outbox(monkeypatch):
    """Turn email on, but collect the messages instead of sending them."""
    sent = []

    class FakeSMTP:
        def __init__(self, host, port, timeout):
            assert (host, port) == ("smtp.example.com", 587)

        def __enter__(self):
            return self

        def __exit__(self, *args):
            pass

        def starttls(self, context):
            self.encrypted = True

        def login(self, user, password):
            assert self.encrypted

        def send_message(self, msg):
            assert self.encrypted
            sent.append(msg)

    class InstantThread:
        def __init__(self, target, args):
            self.start = lambda: target(*args)

    monkeypatch.setattr(mailer.smtplib, "SMTP", FakeSMTP)
    monkeypatch.setattr(app_module.threading, "Thread", InstantThread)
    settings = {"SMTP_HOST": "smtp.example.com", "SMTP_PORT": "587", "SMTP_USER": "u",
                "SMTP_PASSWORD": "p", "MAIL_FROM": "app@example.com", "APP_URL": "https://copilot.example"}
    for name, value in settings.items():
        monkeypatch.setenv(name, value)
    return sent


def ask_for_token(client, outbox):
    client.post("/forgot", data={"email": EMAIL.upper()}, headers={"Host": "evil.example"})
    return re.search(r"https://copilot\.example/reset/(\S+)", outbox[-1].get_content()).group(1)


def test_reset_by_email_ends_old_logins(user, outbox):
    assert user.get("/dashboard").status_code == 200
    phone = app_module.app.test_client()
    token = ask_for_token(phone, outbox)
    assert outbox[0]["To"] == EMAIL

    short = {"password": "short-7", "confirm": "short-7"}
    assert b"at least 8 characters" in phone.post(f"/reset/{token}", data=short).data
    new = {"password": "second-password", "confirm": "second-password"}
    assert phone.post(f"/reset/{token}", data=new).location == "/login"

    assert user.get("/dashboard").location == "/login"                    # old login ended
    assert b"Link expired" in phone.get(f"/reset/{token}").data           # link works once
    phone.post("/login", data={"email": EMAIL, "password": "second-password"})
    assert phone.get("/dashboard").status_code == 200


def test_unknown_email_gets_the_same_answer_and_no_message(user, outbox):
    known = user.post("/forgot", data={"email": EMAIL}).data
    unknown = user.post("/forgot", data={"email": "nobody@example.com"}).data
    assert known == unknown
    assert len(outbox) == 1


def test_email_failure_does_not_break_the_page(user, outbox, monkeypatch):
    def fail(*args, **kwargs):
        raise OSError("mail server is down")

    monkeypatch.setattr(mailer.smtplib, "SMTP", fail)
    assert user.post("/forgot", data={"email": EMAIL}).status_code == 200


def test_without_email_settings_the_page_says_so(user):
    assert b"not available yet" in user.post("/forgot", data={"email": EMAIL}).data


def test_login_ends_when_the_account_is_deleted_elsewhere(user):
    with SessionLocal() as db:
        db.query(models.User).delete()
        db.commit()
    assert user.get("/history").location == "/login"
