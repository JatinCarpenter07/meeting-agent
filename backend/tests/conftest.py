"""Test settings and fixtures. Environment variables override .env, so tests never use
real keys or the development database."""
import os

from cryptography.fernet import Fernet

os.environ.update({
    "DATABASE_URL": os.getenv(
        "TEST_DATABASE_URL",
        "postgresql+psycopg://meeting:meeting@localhost:5432/meeting_agent_test"),
    "JWT_SECRET": "test-jwt-secret-that-is-long-enough-123456",
    "FERNET_KEY": Fernet.generate_key().decode(),
    "LLM_BASE_URL": "http://llm.invalid",
    "LLM_API_KEY": "test",
    "LANGFUSE_PUBLIC_KEY": "",
    "LANGFUSE_SECRET_KEY": "",
    "MCP_SHARED_SECRET": "test",
    "UI_SHARED_SECRET": "",
    "TODOIST_CLIENT_ID": "cid",
    "TODOIST_CLIENT_SECRET": "csecret",
})

import pytest  # noqa: E402
from sqlalchemy import create_engine, text  # noqa: E402
from sqlalchemy.engine import make_url  # noqa: E402
from sqlalchemy.exc import OperationalError  # noqa: E402

from app.core import tracing  # noqa: E402


@pytest.fixture(autouse=True)
def no_tracing(monkeypatch):
    """Tests never send anything to Langfuse."""
    monkeypatch.setattr(tracing, "get_client", lambda: None)


@pytest.fixture(scope="session")
def pg_engine():
    url = make_url(os.environ["DATABASE_URL"])
    if not url.database.endswith("_test"):  # the tables below get dropped
        pytest.exit("TEST_DATABASE_URL must name a database ending in _test.")
    admin = create_engine(url.set(database="postgres"), isolation_level="AUTOCOMMIT")
    try:
        with admin.connect() as conn:
            if not conn.scalar(text("SELECT 1 FROM pg_database WHERE datname = :n"),
                               {"n": url.database}):
                conn.execute(text(f'CREATE DATABASE "{url.database}"'))
    except OperationalError:
        pytest.fail("PostgreSQL is not running. Run: docker compose up -d postgres")
    finally:
        admin.dispose()

    from app.db.models import Base
    from app.db.session import engine
    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
    return engine


@pytest.fixture
def pg(pg_engine):
    """An empty PostgreSQL test database."""
    yield pg_engine
    with pg_engine.begin() as conn:
        conn.execute(text("TRUNCATE users, guest_sessions, audit_events CASCADE"))
