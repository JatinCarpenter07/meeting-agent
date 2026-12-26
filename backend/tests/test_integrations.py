import pytest
from cryptography.fernet import Fernet

from app.core.config import get_settings
from app.core.encryption import decrypt_token, encrypt_token
from app.providers import registry
from app.providers.tasks.todoist.provider import TodoistProvider, _to_connection

@pytest.fixture(autouse=True)
def dummy_settings(monkeypatch):
    for name in ("DATABASE_URL", "JWT_SECRET", "LLM_BASE_URL", "LLM_API_KEY"):
        monkeypatch.setenv(name, "test")
    monkeypatch.setenv("FERNET_KEY", Fernet.generate_key().decode())
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()

def test_token_encryption_roundtrip():
    secret = encrypt_token("abc123")
    assert secret != "abc123"
    assert decrypt_token(secret) == "abc123"

def test_providers_are_registered():
    assert {p["key"] for p in registry.describe()} == {"todoist", "email"}

def test_todoist_auth_url(monkeypatch):
    monkeypatch.setenv("TODOIST_CLIENT_ID", "cid")
    monkeypatch.setenv("TODOIST_CLIENT_SECRET", "secret")
    get_settings.cache_clear()
    url = TodoistProvider().auth_url("user", "abc")
    assert "state=abc" in url and "scope=data%3Aread%2Ctask%3Aadd" in url
    assert "secret" not in url

def test_retried_refresh_keeps_old_refresh_token():
    conn = _to_connection({"access_token": "new", "expires_in": 3600}, "old")
    assert conn.refresh_token == "old"