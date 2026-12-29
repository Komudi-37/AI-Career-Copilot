"""Shared test setup. pytest loads this file before any test file.

The tests must never touch the real database or the real Groq API, so this file:
1. stops python-dotenv from reading your .env,
2. points the app at a temporary SQLite database,
3. makes every web request fail unless a test replaces it.
"""
import os
import tempfile

import dotenv

dotenv.load_dotenv = lambda *args, **kwargs: False

_db_dir = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)  # Windows keeps the file open
os.environ["DATABASE_URL"] = f"sqlite:///{_db_dir.name}/test.db"
os.environ["SECRET_KEY"] = "only-for-tests"
os.environ["GROQ_API_KEY"] = "only-for-tests"
for name in ("FLASK_DEBUG", "COOKIE_SECURE", "TRUST_PROXY", "RATELIMIT_STORAGE_URI", "SMTP_HOST",
             "RENDER", "AI_DAILY_LIMIT"):
    os.environ.pop(name, None)

import pytest

import ai
import app as app_module
from db import Base, engine

assert engine.url.get_backend_name() == "sqlite", "tests must not use the real database"


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    def refuse(*args, **kwargs):
        raise AssertionError("a test tried to use the network")

    monkeypatch.setattr(ai.requests, "post", refuse)


@pytest.fixture
def client():
    """A browser-like client on an empty database, with CSRF and rate limits off."""
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    app_module.app.config.update(TESTING=True, WTF_CSRF_ENABLED=False)
    app_module.limiter.enabled = False
    return app_module.app.test_client()


@pytest.fixture
def user(client):
    """`client`, signed up and logged in."""
    details = {"email": "asha@example.com", "password": "first-password"}
    client.post("/signup", data=details)
    client.post("/login", data=details)
    return client
