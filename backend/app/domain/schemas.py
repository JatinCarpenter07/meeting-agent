from datetime import date
from enum import Enum
from typing import Literal

from pydantic import BaseModel, Field


class Priority(str, Enum):
    high = "high"
    medium = "medium"
    low = "low"


OwnerStatus = Literal["resolved", "ambiguous", "unknown", "unassigned"]
DeadlineStatus = Literal["resolved", "missing", "vague", "unparsed"]


class MemberRef(BaseModel):
    """A person who can own tasks. A guest has only names; a user has saved members (with id)."""
    id: str | None = None
    name: str
    email: str | None = None
    aliases: list[str] = Field(default_factory=list)


class Transcript(BaseModel):
    """Normalised output of every input adapter (text now, audio later)."""
    text: str
    title: str = "Untitled meeting"
    meeting_date: date
    attendees: list[MemberRef] = Field(default_factory=list)
    source_type: str = "text"


class ExtractedTask(BaseModel):
    """What the LLM returns. Owner and deadline are raw text only."""
    title: str
    description: str | None = None
    owner_name: str | None = None
    owner_inferred: bool = False
    deadline_text: str | None = None
    priority: Priority = Priority.medium
    source_quote: str


class ExtractionResult(BaseModel):
    tasks: list[ExtractedTask] = Field(default_factory=list)


class TaskDraft(BaseModel):
    """A task after owner and date resolution, ready for the review screen."""
    title: str
    description: str | None = None
    owner_name: str | None = None
    owner_status: OwnerStatus = "unassigned"
    owner_member: str | None = None
    owner_member_id: str | None = None
    owner_candidates: list[str] = Field(default_factory=list)
    owner_inferred: bool = False
    deadline_text: str | None = None
    deadline: date | None = None
    deadline_status: DeadlineStatus = "missing"
    priority: Priority = Priority.medium
    source_quote: str
    flagged: bool = False  # quotes a suspicious line, so it starts unticked


class ClarificationQuestion(BaseModel):
    task_index: int
    kind: Literal["owner", "deadline", "vague"]
    question: str
    options: list[str] = Field(default_factory=list)


class RejectedTask(BaseModel):
    title: str
    source_quote: str
    reason: str


class PipelineResult(BaseModel):
    tasks: list[TaskDraft]
    rejected: list[RejectedTask]
    questions: list[ClarificationQuestion]


class SummaryResult(BaseModel):
    """What the summarize step returns."""
    summary: str
    decisions: list[str] = Field(default_factory=list)