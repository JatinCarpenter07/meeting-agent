import logging
import uuid
from datetime import datetime, timezone

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.agents import graph
from app.db.models import Meeting, Member, Task
from app.db.session import SessionLocal
from app.domain.meeting_schemas import ReviewTaskIn
from app.domain.schemas import MemberRef, Transcript

log = logging.getLogger(__name__)

AWAITING = ("awaiting_clarification", "awaiting_review")


def to_member_refs(members: list[Member]) -> list[MemberRef]:
    return [MemberRef(id=str(m.id), name=m.name, email=m.email,
                      aliases=list(m.aliases or [])) for m in members]


def sync_from_graph(meeting: Meeting, snap: dict) -> None:
    """Copy the graph's current step (and the summary, once it exists) onto the row."""
    meeting.status = snap["status"]
    summary = (snap.get("values") or {}).get("summary")
    if summary:
        meeting.summary = summary


def status_view(meeting: Meeting) -> dict:
    if meeting.status in AWAITING:
        snap = graph.get_status(str(meeting.id))
    else:
        snap = {"status": meeting.status, "payload": None, "values": {}}
    return graph.snapshot_view(snap)


def run_meeting_job(meeting_id: uuid.UUID, transcript: Transcript, user_id: str,
                    reference_ids: list[str]) -> None:
    """Background task: run the graph until its first pause, then record the outcome."""
    snap = None
    try:
        snap = graph.start(str(meeting_id), transcript, user_id, reference_ids)
    except Exception:  # noqa: BLE001
        log.exception("meeting %s failed while processing", meeting_id)
    with SessionLocal() as db:
        meeting = db.get(Meeting, meeting_id)
        if meeting is None:  # deleted while it was processing
            graph.delete_thread(str(meeting_id))
            return
        if snap and snap["status"] in AWAITING:
            sync_from_graph(meeting, snap)
        else:
            meeting.status = "failed"
        db.commit()


def save_review(db: Session, meeting: Meeting, tasks: list[ReviewTaskIn]) -> tuple[int, int]:
    """Replace the meeting's tasks with the reviewed ones. Returns (approved, rejected).
    Does not commit: the caller commits after the graph has been resumed."""
    members = {str(m.id): m for m in db.scalars(
        select(Member).where(Member.user_id == meeting.user_id))}
    db.execute(delete(Task).where(Task.meeting_id == meeting.id))
    approved = rejected = 0
    for t in tasks:
        # never trust an owner id from the client: it must be one of this user's members
        member = members.get(t.owner_member_id) if t.owner_member_id else None
        raw_owner = (t.owner_name or (member.name if member else None) or "").strip()
        db.add(Task(
            meeting_id=meeting.id,
            title=t.title.strip()[:500] or "Untitled task",
            description=t.description,
            owner_member_id=member.id if member else None,
            owner_name_raw=raw_owner[:200] or None,
            deadline=t.deadline,
            priority=t.priority.value,
            source_quote=t.source_quote,
            status="approved" if t.approved else "rejected",
            created_at=datetime.now(timezone.utc)))  # keeps the review order
        if t.approved:
            approved += 1
        else:
            rejected += 1
    return approved, rejected