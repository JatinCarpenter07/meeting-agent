import re
from datetime import datetime, timedelta, timezone
from urllib.parse import urlencode

import httpx

from app.core.config import get_settings
from app.domain.schemas import TaskDraft
from app.providers.base import (Assignee, Connection, Container, ExternalRef, OAuthError,
                                ProviderError)
from app.providers.mcp_client import MCPCallError, call_mcp_tool

AUTH_URL = "https://app.todoist.com/oauth/authorize"
TOKEN_URL = "https://api.todoist.com/oauth/access_token"
REVOKE_URL = "https://api.todoist.com/api/v1/revoke"
SCOPES = "data:read,task:add"
PRIORITY = {"high": 4, "medium": 3, "low": 2}  # 4 is the most urgent in the Todoist API


def _to_connection(data: dict, old_refresh: str | None = None) -> Connection:
    seconds = data.get("expires_in")
    return Connection(
        provider_key="todoist",
        access_token=data["access_token"],
        # a retried refresh may omit the refresh token, so keep the stored one
        refresh_token=data.get("refresh_token") or old_refresh,
        expires_at=(datetime.now(timezone.utc) + timedelta(seconds=seconds)
                    if seconds else None),
        scopes=data.get("scope"))


class TodoistProvider:
    key = "todoist"
    display_name = "Todoist"
    capabilities = {"oauth", "containers", "assignment"}

    @property
    def mcp_endpoint(self) -> str:
        return get_settings().todoist_mcp_url

    def auth_url(self, user_id: str, state: str) -> str:
        s = get_settings()
        if not s.todoist_client_id or not s.todoist_client_secret:
            raise OAuthError("Todoist is not configured on the server.")
        return AUTH_URL + "?" + urlencode({
            "client_id": s.todoist_client_id, "scope": SCOPES, "state": state,
            "response_type": "code", "redirect_uri": s.todoist_redirect_uri})

    async def _token_request(self, extra: dict) -> dict:
        s = get_settings()
        form = {"client_id": s.todoist_client_id,
                "client_secret": s.todoist_client_secret, **extra}
        try:
            async with httpx.AsyncClient(timeout=20) as client:
                r = await client.post(TOKEN_URL, data=form)
            data = r.json()
        except (httpx.HTTPError, ValueError) as e:
            raise OAuthError("Could not reach Todoist.") from e
        if r.status_code != 200 or "access_token" not in data:
            raise OAuthError("Todoist rejected the request.", data.get("error"))
        return data

    async def handle_callback(self, user_id: str, code: str) -> Connection:
        data = await self._token_request(
            {"code": code, "redirect_uri": get_settings().todoist_redirect_uri})
        return _to_connection(data)

    async def refresh(self, conn: Connection) -> Connection:
        data = await self._token_request(
            {"grant_type": "refresh_token", "refresh_token": conn.refresh_token})
        return _to_connection(data, conn.refresh_token)

    async def disconnect(self, conn: Connection) -> None:
        s = get_settings()
        async with httpx.AsyncClient(timeout=20) as client:
            r = await client.post(
                REVOKE_URL, auth=(s.todoist_client_id, s.todoist_client_secret),
                data={"token": conn.access_token, "token_type_hint": "access_token"})
        r.raise_for_status()

    async def _call(self, conn: Connection, tool: str, args: dict, writes: bool = False) -> dict:
        try:
            result = await call_mcp_tool(self.mcp_endpoint, tool, args,
                                         {"X-Todoist-Token": conn.access_token})
        except MCPCallError as e:
            found = re.search(r"TODOIST_([A-Z_]+): (.*)", str(e), re.S)
            if found:
                raise ProviderError(found[1], found[2]) from e
            if e.__cause__ is None:  # the tool itself failed without a code
                raise ProviderError("ERROR", "Todoist could not complete the request.") from e
            # transport failure: during a write we cannot know whether it happened
            raise ProviderError("TIMEOUT" if writes else "UNAVAILABLE", str(e)) from e
        return result.structured_content

    async def list_containers(self, conn: Connection) -> list[Container]:
        data = await self._call(conn, "list_containers", {})
        return [Container(**p) for p in data["containers"]]

    async def list_assignees(self, conn: Connection, container_id: str) -> list[Assignee]:
        data = await self._call(conn, "list_assignees", {"container_id": container_id})
        return [Assignee(**p) for p in data["assignees"]]

    async def create_task(self, conn: Connection, container_id: str, task: TaskDraft,
                          assignee_id: str | None = None) -> ExternalRef:
        args = {"content": task.title, "project_id": container_id,
                "priority": PRIORITY[task.priority.value], "description": task.description,
                "due_date": task.deadline.isoformat() if task.deadline else None,
                "assignee_id": assignee_id}
        return ExternalRef(**await self._call(conn, "create_task", args, writes=True))
