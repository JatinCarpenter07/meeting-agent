import uuid
from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from app.domain.schemas import ClarificationQuestion, RejectedTask, TaskDraft


class MeetingCreate(BaseModel):
    title: str = Field(default="Untitled meeting", min_length=1, max_length=300)
    meeting_date: date | None = None
    transcript: str
    attendee_ids: list[uuid.UUID] = Field(default_factory=list, max_length=50)
    reference_ids: list[uuid.UUID] = Field(default_factory=list, max_length=3)


class AnswerIn(BaseModel):
    task_index: int = Field(ge=0)
    kind: Literal["owner", "deadline", "vague"]
    answer: str = Field(max_length=500)


class AnswersRequest(BaseModel):
    answers: list[AnswerIn]


class ReviewTaskIn(TaskDraft):
    approved: bool = True


class ApproveRequest(BaseModel):
    tasks: list[ReviewTaskIn]


class MeetingListItem(BaseModel):
    id: uuid.UUID
    title: str
    meeting_date: date
    status: str
    task_count: int = 0          # approved tasks
    created_at: datetime


class MeetingStatusOut(BaseModel):
    status: str
    questions: list[ClarificationQuestion] = Field(default_factory=list)
    tasks: list[TaskDraft] = Field(default_factory=list)
    rejected: list[RejectedTask] = Field(default_factory=list)
    summary: str = ""
    flagged_lines: list[str] = Field(default_factory=list)
    scan_notice: str = ""


class AttendeeOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    name: str
    email: str


class ReferenceOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    title: str
    meeting_date: date


class TaskOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    title: str
    description: str | None
    owner_member_id: uuid.UUID | None
    owner_name_raw: str | None
    deadline: date | None
    priority: str
    source_quote: str
    status: str


class ClarificationOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    question: str
    answer: str | None


class MeetingDetail(MeetingListItem):
    source_type: str
    transcript_text: str
    summary: str | None
    attendees: list[AttendeeOut]
    references: list[ReferenceOut]
    tasks: list[TaskOut]
    clarifications: list[ClarificationOut]