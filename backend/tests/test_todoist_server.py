"""Todoist is mocked: no network and no real account."""
import asyncio
import json
from types import SimpleNamespace

import httpx
import pytest

from mcp_servers.todoist_server import server

CTX = SimpleNamespace(headers={"x-todoist-token": "tok"})


def mock_todoist(monkeypatch, handler):
    monkeypatch.setattr(server, "_client", lambda token: httpx.AsyncClient(
        transport=httpx.MockTransport(handler)))


def test_list_containers_reads_every_page(monkeypatch):
    def handler(request):
        if "cursor" not in request.url.params:
            return httpx.Response(200, json={"results": [{"id": "1", "name": "A"}],
                                             "next_cursor": "c2"})
        return httpx.Response(200, json={"results": [{"id": "2", "name": "B"}],
                                         "next_cursor": None})

    mock_todoist(monkeypatch, handler)
    result = asyncio.run(server.list_containers(CTX))
    assert [p["name"] for p in result["containers"]] == ["A", "B"]


def test_create_task_sends_the_expected_fields(monkeypatch):
    sent = {}

    def handler(request):
        sent.update(json.loads(request.content))
        return httpx.Response(200, json={"id": "abc"})

    mock_todoist(monkeypatch, handler)
    result = asyncio.run(server.create_task(CTX, "Send budget", "p1", 4, None, "2026-12-30"))
    assert result["external_id"] == "abc"
    assert sent == {"content": "Send budget", "project_id": "p1", "priority": 4,
                    "due_date": "2026-12-30",
                    "deadline_date": "2026-12-30"}


@pytest.mark.parametrize("response, code", [
    (httpx.Response(401), "TODOIST_UNAUTHORIZED"),
    (httpx.Response(429), "TODOIST_RATE_LIMIT"),
    (httpx.Response(403, json={"error_tag": "MAX_ITEMS_LIMIT_REACHED"}), "TODOIST_LIMIT"),
    (httpx.Response(500), "TODOIST_ERROR"),
])
def test_errors_carry_a_code(monkeypatch, response, code):
    mock_todoist(monkeypatch, lambda request: response)
    with pytest.raises(server.TodoistError, match=code):
        asyncio.run(server.create_task(CTX, "x", "p1"))


def test_missing_token_is_refused():
    with pytest.raises(server.TodoistError, match="TODOIST_UNAUTHORIZED"):
        asyncio.run(server.list_containers(SimpleNamespace(headers={})))


def test_assignee_is_sent_when_given(monkeypatch):
    sent = {}

    def handler(request):
        sent.update(json.loads(request.content))
        return httpx.Response(200, json={"id": "abc"})

    mock_todoist(monkeypatch, handler)
    asyncio.run(server.create_task(CTX, "x", "p1", assignee_id="u7"))
    assert sent["assignee_id"] == "u7"


def test_list_assignees(monkeypatch):
    person = {"id": "u7", "name": "Rahul", "email": "r@example.com"}
    mock_todoist(monkeypatch, lambda request: httpx.Response(
        200, json={"results": [person], "next_cursor": None}))
    assert asyncio.run(server.list_assignees(CTX, "p1")) == {"assignees": [person]}
