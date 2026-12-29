from datetime import datetime
from typing import Protocol

from pydantic import BaseModel, Field

from app.domain.schemas import TaskDraft, Transcript


class Connection(BaseModel):
    provider_key: str
    access_token: str
    refresh_token: str | None = None
    expires_at: datetime | None = None
    settings: dict = Field(default_factory=dict)
    scopes: str | None = None


class Container(BaseModel):          # a Todoist project, Jira project, Trello list
    id: str
    name: str


class Assignee(BaseModel):           # someone a task in a container can be assigned to
    id: str
    name: str
    email: str | None = None


class ExternalRef(BaseModel):
    external_id: str
    external_url: str | None = None


class Recipient(BaseModel):
    name: str
    email: str


class Message(BaseModel):
    subject: str
    body_text: str
    body_html: str | None = None
    reply_to: str | None = None      # the organizer, so replies reach a person
    from_name: str | None = None


class SendResult(BaseModel):
    ok: bool
    error: str | None = None
    unknown: bool = False            # the message may or may not have gone out


class OAuthError(RuntimeError):
    def __init__(self, message: str, code: str | None = None):
        super().__init__(message)
        self.code = code


class ProviderError(RuntimeError):
    """A provider call failed. code: UNAUTHORIZED, LIMIT, RATE_LIMIT, UNAVAILABLE,
    TIMEOUT (outcome unknown) or ERROR."""

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


class InputAdapter(Protocol):
    key: str
    async def to_transcript(self, payload: dict) -> Transcript: ...


class TaskProvider(Protocol):
    key: str
    display_name: str
    mcp_endpoint: str
    capabilities: set[str]           # oauth, containers, assignment
    def auth_url(self, user_id: str, state: str) -> str: ...
    async def handle_callback(self, user_id: str, code: str) -> Connection: ...
    async def list_containers(self, conn: Connection) -> list[Container]: ...
    async def list_assignees(self, conn: Connection,
                             container_id: str) -> list[Assignee]: ...
    async def create_task(self, conn: Connection, container_id: str, task: TaskDraft,
                          assignee_id: str | None = None) -> ExternalRef: ...
    async def disconnect(self, conn: Connection) -> None: ...
    async def refresh(self, conn: Connection) -> Connection: ...


class NotificationProvider(Protocol):
    key: str
    display_name: str
    mcp_endpoint: str
    async def send(self, recipient: Recipient, message: Message) -> SendResult: ...


class ProviderRegistry:
    def __init__(self) -> None:
        self._inputs: dict[str, InputAdapter] = {}
        self._tasks: dict[str, TaskProvider] = {}
        self._notify: dict[str, NotificationProvider] = {}

    def register_input(self, p: InputAdapter) -> None:
        self._inputs[p.key] = p

    def register_task(self, p: TaskProvider) -> None:
        self._tasks[p.key] = p

    def register_notify(self, p: NotificationProvider) -> None:
        self._notify[p.key] = p

    def get_input(self, key: str) -> InputAdapter:
        return self._inputs[key]

    def get_task(self, key: str) -> TaskProvider:
        return self._tasks[key]

    def get_notify(self, key: str) -> NotificationProvider:
        return self._notify[key]

    def describe(self) -> list[dict]:
        """Used by GET /integrations (Day 3). The UI draws one button per entry."""
        items = [{"key": p.key, "name": p.display_name, "type": "task",
                  "capabilities": sorted(p.capabilities), "mcp_endpoint": p.mcp_endpoint}
                 for p in self._tasks.values()]
        items += [{"key": p.key, "name": p.display_name, "type": "notification",
                   "capabilities": [], "mcp_endpoint": p.mcp_endpoint}
                  for p in self._notify.values()]
        return items


registry = ProviderRegistry()
