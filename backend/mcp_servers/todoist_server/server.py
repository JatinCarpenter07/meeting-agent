"""Todoist MCP server. The user's token arrives in a request header, never as a tool argument."""
import re
from typing import Any

import httpx
from mcp.server.mcpserver import Context, MCPServer
from mcp.server.mcpserver.exceptions import ToolError

from mcp_servers.security import serve

API = "https://api.todoist.com/api/v1"
TOKEN_HEADER = "x-todoist-token"
MAX_PAGES = 20  # 20 x 200 projects; stops a bad cursor from looping forever

mcp = MCPServer("todoist")


class TodoistError(ToolError):  # ToolError keeps our message; other errors are hidden
    """The message starts with a code that the API reads."""

    def __init__(self, code: str, message: str):
        super().__init__(f"{code}: {message}")


def _client(token: str) -> httpx.AsyncClient:
    return httpx.AsyncClient(headers={"Authorization": f"Bearer {token}"}, timeout=20)


def _token(ctx: Context) -> str:
    token = (ctx.headers or {}).get(TOKEN_HEADER, "")
    if not token:
        raise TodoistError("TODOIST_UNAUTHORIZED", "No Todoist token was sent.")
    return token


def _check(r: httpx.Response) -> dict:
    if r.status_code == 401:
        raise TodoistError("TODOIST_UNAUTHORIZED", "The Todoist token is expired or invalid.")
    if r.status_code == 429:
        raise TodoistError("TODOIST_RATE_LIMIT", "Too many requests. Try again shortly.")
    try:
        data = r.json()
    except ValueError:
        data = {}
    if r.is_success:
        return data
    tag = str(data.get("error_tag", ""))
    if "LIMIT" in tag or "MAX_" in tag or "max_count" in (data.get("error_extra") or {}):
        raise TodoistError("TODOIST_LIMIT", "Your Todoist plan limit has been reached.")
    raise TodoistError("TODOIST_ERROR",
                       f"Todoist returned HTTP {r.status_code} {tag}".strip() + ".")


async def _request(token: str, method: str, path: str, **kwargs) -> dict:
    try:
        async with _client(token) as client:
            return _check(await client.request(method, f"{API}{path}", **kwargs))
    except httpx.ConnectError as e:  # never reached Todoist, so nothing was created
        raise TodoistError("TODOIST_UNAVAILABLE", "Could not reach Todoist.") from e
    except httpx.HTTPError as e:  # sent, but no answer: the outcome is unknown
        raise TodoistError("TODOIST_TIMEOUT", "Todoist did not answer in time.") from e


@mcp.tool()
def ping() -> str:
    """Connection check."""
    return "todoist ok"


async def _read_all(token: str, path: str) -> list[dict]:
    """Follow next_cursor until every page is read."""
    items, cursor = [], None
    for _ in range(MAX_PAGES):
        params = {"limit": 200, **({"cursor": cursor} if cursor else {})}
        data = await _request(token, "GET", path, params=params)
        items += data.get("results", [])
        cursor = data.get("next_cursor")
        if not cursor:
            break
    return items


@mcp.tool()
async def list_containers(ctx: Context) -> dict[str, Any]:
    """All the user's Todoist projects."""
    projects = await _read_all(_token(ctx), "/projects")
    return {"containers": [{"id": p["id"], "name": p["name"]} for p in projects]}


@mcp.tool()
async def list_assignees(ctx: Context, container_id: str) -> dict[str, Any]:
    """People a task in this project can be assigned to (the project's collaborators)."""
    if not re.fullmatch(r"[A-Za-z0-9_-]+", container_id):  # it becomes part of the URL
        raise TodoistError("TODOIST_ERROR", "Invalid project id.")
    people = await _read_all(_token(ctx), f"/projects/{container_id}/collaborators")
    return {"assignees": [{"id": p["id"], "name": p["name"], "email": p["email"]}
                          for p in people]}


@mcp.tool()
async def create_task(ctx: Context, content: str, project_id: str, priority: int = 1,
                      description: str | None = None, due_date: str | None = None,
                      assignee_id: str | None = None) -> dict[str, Any]:
    """Create one task. priority: 4 is the most urgent, 1 is normal. due_date: YYYY-MM-DD."""
    body = {"content": content[:500], "project_id": project_id, "priority": priority}
    if description:
        body["description"] = description[:16383]
    if due_date:  # the calendar date and Todoist's separate "Deadline" field
        body["due_date"] = body["deadline_date"] = due_date
    if assignee_id:
        body["assignee_id"] = assignee_id
    data = await _request(_token(ctx), "POST", "/tasks", json=body)
    return {"external_id": data["id"],
            "external_url": f"https://app.todoist.com/app/task/{data['id']}"}


if __name__ == "__main__":
    serve(mcp, port=8001, service_name="todoist-mcp")
