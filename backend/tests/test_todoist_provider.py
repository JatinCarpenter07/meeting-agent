import asyncio
from datetime import date
from types import SimpleNamespace

import pytest

from app.domain.schemas import TaskDraft
from app.providers.base import Assignee, Connection, ProviderError
from app.providers.mcp_client import MCPCallError
from app.providers.tasks.todoist import provider as todoist
from app.services import integration_service
from app.services.assignee_match import match_assignee

CONN = Connection(provider_key="todoist", access_token="tok")


@pytest.fixture(autouse=True)
def fake_settings(monkeypatch):
    monkeypatch.setattr(todoist, "get_settings",
                        lambda: SimpleNamespace(todoist_mcp_url="http://mcp"))


def test_create_task_maps_priority_deadline_and_assignee(monkeypatch):
    sent = {}

    async def fake(url, tool, args, headers):
        sent.update(args)
        return SimpleNamespace(structured_content={"external_id": "1", "external_url": "u"})

    monkeypatch.setattr(todoist, "call_mcp_tool", fake)
    task = TaskDraft(title="T", priority="high", deadline=date(2026, 12, 30), source_quote="q")
    asyncio.run(todoist.TodoistProvider().create_task(CONN, "p1", task, "u7"))
    assert (sent["priority"], sent["due_date"], sent["assignee_id"]) == (4, "2026-12-30", "u7")


def test_error_code_is_read(monkeypatch):
    async def fake(*args):
        raise MCPCallError("Error executing tool x: TODOIST_LIMIT: Plan limit reached.")

    monkeypatch.setattr(todoist, "call_mcp_tool", fake)
    with pytest.raises(ProviderError) as info:
        asyncio.run(todoist.TodoistProvider().list_containers(CONN))
    assert info.value.code == "LIMIT"


def test_unauthorized_refreshes_once_and_retries(monkeypatch):
    tokens = iter(["old", "new"])
    monkeypatch.setattr(integration_service, "get_valid_access_token",
                        lambda *a, **k: next(tokens))
    used = []

    async def action(provider, conn):
        used.append(conn.access_token)
        if conn.access_token == "old":
            raise ProviderError("UNAUTHORIZED", "expired")
        return "ok"

    assert integration_service.call_with_refresh(None, "u", "todoist", action) == "ok"
    assert used == ["old", "new"]


def test_assignee_matching():
    people = [Assignee(id="1", name="Rahul", email="a@x.com"),
              Assignee(id="2", name="Rahul", email="b@x.com")]
    assert match_assignee("B@x.com", "Rahul", people).id == "2"
    assert match_assignee("c@x.com", "Rahul", people) is None
