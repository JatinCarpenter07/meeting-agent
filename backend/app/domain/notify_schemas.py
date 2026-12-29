import uuid

from pydantic import BaseModel, Field


class RecipientIn(BaseModel):
    member_id: uuid.UUID
    task_ids: list[uuid.UUID] = Field(min_length=1, max_length=50)


class NotifyRequest(BaseModel):
    recipients: list[RecipientIn] = Field(min_length=1, max_length=100)
    include_summary: bool = False
    resend: bool = False


class PreviewMessage(BaseModel):
    member_id: uuid.UUID
    name: str
    email: str
    subject: str
    body_text: str
    notify_enabled: bool
    already_sent: bool


class NotifyPreview(BaseModel):
    messages: list[PreviewMessage]


class NotifyResult(BaseModel):
    member_id: uuid.UUID
    name: str
    status: str  # sent | failed | unknown | skipped
    message: str | None = None


class NotifyResponse(BaseModel):
    results: list[NotifyResult]
