import uuid
from datetime import date

from pydantic import BaseModel, Field

from app.providers.base import Assignee


class ExportRequest(BaseModel):
    container_id: str = Field(min_length=1, max_length=100)
    task_ids: list[uuid.UUID] = Field(min_length=1, max_length=50)
    # task id -> collaborator id, or null for unassigned; leave a task out to auto-match
    assignees: dict[uuid.UUID, str | None] = Field(default_factory=dict)
    re_export: bool = False


class ExportResult(BaseModel):
    task_id: uuid.UUID
    title: str
    status: str  # created | skipped | failed | unknown | not_attempted
    message: str | None = None
    url: str | None = None
    warning: str | None = None


class ExportResponse(BaseModel):
    results: list[ExportResult]


class PreviewTask(BaseModel):
    task_id: uuid.UUID
    title: str
    owner: str | None
    deadline: date | None
    priority: str
    suggested_assignee_id: str | None
    export_status: str | None
    external_url: str | None


class ExportPreview(BaseModel):
    assignees: list[Assignee]
    tasks: list[PreviewTask]
