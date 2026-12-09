import uuid
from typing import Literal

from anyio import from_thread
from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.agents import graph
from app.agents.nodes.date_resolver import today_ist
from app.api.deps import get_current_user
from app.core.config import get_settings
from app.db.models import (Clarification, Meeting, MeetingAttendee, MeetingReference,
                           Member, Task, User)
from app.db.session import get_db
from app.domain.meeting_schemas import (AnswersRequest, ApproveRequest, AttendeeOut,
                                        ClarificationOut, MeetingCreate, MeetingDetail,
                                        MeetingListItem, MeetingStatusOut, ReferenceOut,
                                        TaskOut)
from app.providers import registry
from app.services import audit
from app.services.meeting_service import (run_meeting_job, save_review, status_view,
                                          sync_from_graph, to_member_refs)

router = APIRouter(prefix="/meetings", tags=["meetings"])


def _get_owned(db: Session, user: User, meeting_id: uuid.UUID) -> Meeting:
    meeting = db.scalar(
        select(Meeting).where(Meeting.id == meeting_id, Meeting.user_id == user.id))
    if meeting is None:
        raise HTTPException(404, "Meeting not found.")
    return meeting


def _list_item(m: Meeting, task_count: int = 0) -> MeetingListItem:
    return MeetingListItem(id=m.id, title=m.title, meeting_date=m.meeting_date,
                           status=m.status, task_count=task_count, created_at=m.created_at)


def _detail(db: Session, m: Meeting) -> MeetingDetail:
    tasks = list(db.scalars(
        select(Task).where(Task.meeting_id == m.id).order_by(Task.created_at)))
    attendees = list(db.scalars(
        select(Member).join(MeetingAttendee, MeetingAttendee.member_id == Member.id)
        .where(MeetingAttendee.meeting_id == m.id).order_by(Member.name)))
    references = list(db.scalars(
        select(Meeting).join(MeetingReference, MeetingReference.referenced_meeting_id == Meeting.id)
        .where(MeetingReference.meeting_id == m.id)))
    clarifications = list(db.scalars(
        select(Clarification).where(Clarification.meeting_id == m.id)))
    base = _list_item(m, sum(1 for t in tasks if t.status == "approved"))
    return MeetingDetail(
        **base.model_dump(), source_type=m.source_type, transcript_text=m.transcript_text,
        summary=m.summary,
        attendees=[AttendeeOut.model_validate(a) for a in attendees],
        references=[ReferenceOut.model_validate(r) for r in references],
        tasks=[TaskOut.model_validate(t) for t in tasks],
        clarifications=[ClarificationOut.model_validate(c) for c in clarifications])


@router.post("", response_model=MeetingListItem, status_code=202)
def create_meeting(body: MeetingCreate, background: BackgroundTasks,
                   user: User = Depends(get_current_user),
                   db: Session = Depends(get_db)) -> MeetingListItem:
    max_chars = get_settings().meeting_max_chars
    if not body.transcript.strip():
        raise HTTPException(422, "Transcript is empty.")
    if len(body.transcript) > max_chars:
        raise HTTPException(413, f"Transcript is too long (maximum {max_chars} characters).")

    attendee_ids = list(dict.fromkeys(body.attendee_ids))
    reference_ids = list(dict.fromkeys(body.reference_ids))
    attendees = list(db.scalars(select(Member).where(
        Member.user_id == user.id, Member.id.in_(attendee_ids)))) if attendee_ids else []
    if len(attendees) != len(attendee_ids):
        raise HTTPException(422, "One or more attendees were not found.")
    references = list(db.scalars(select(Meeting).where(
        Meeting.user_id == user.id, Meeting.status == "saved",
        Meeting.id.in_(reference_ids)))) if reference_ids else []
    if len(references) != len(reference_ids):
        raise HTTPException(
            422, "One or more reference meetings were not found or are not saved yet.")

    title = body.title.strip() or "Untitled meeting"
    meeting_date = body.meeting_date or today_ist()
    transcript = from_thread.run(registry.get_input("text").to_transcript, {
        "text": body.transcript, "title": title,
        "meeting_date": meeting_date, "attendees": []})
    transcript = transcript.model_copy(update={"attendees": to_member_refs(attendees)})

    meeting = Meeting(user_id=user.id, title=title, meeting_date=meeting_date,
                      source_type="text", transcript_text=body.transcript,
                      status="processing")
    db.add(meeting)
    db.flush()  # the meeting row must exist before the rows that point to it
    db.add_all([MeetingAttendee(meeting_id=meeting.id, member_id=m.id) for m in attendees])
    db.add_all([MeetingReference(meeting_id=meeting.id, referenced_meeting_id=r.id)
                for r in references])
    db.commit()

    background.add_task(run_meeting_job, meeting.id, transcript, str(user.id),
                        [str(r.id) for r in references])
    return _list_item(meeting)


@router.get("", response_model=list[MeetingListItem])
def list_meetings(q: str | None = None, sort: Literal["newest", "oldest"] = "newest",
                  user: User = Depends(get_current_user),
                  db: Session = Depends(get_db)) -> list[MeetingListItem]:
    counts = (select(Task.meeting_id, func.count().label("n"))
              .where(Task.status == "approved").group_by(Task.meeting_id).subquery())
    stmt = (select(Meeting, func.coalesce(counts.c.n, 0))
            .outerjoin(counts, counts.c.meeting_id == Meeting.id)
            .where(Meeting.user_id == user.id))
    if q and q.strip():
        stmt = stmt.where(Meeting.title.icontains(q.strip(), autoescape=True))
    date_order = Meeting.meeting_date.desc() if sort == "newest" else Meeting.meeting_date.asc()
    stmt = stmt.order_by(date_order, Meeting.created_at.desc())
    return [_list_item(m, n) for m, n in db.execute(stmt).all()]


@router.get("/{meeting_id}", response_model=MeetingDetail)
def get_meeting(meeting_id: uuid.UUID, user: User = Depends(get_current_user),
                db: Session = Depends(get_db)) -> MeetingDetail:
    return _detail(db, _get_owned(db, user, meeting_id))


@router.delete("/{meeting_id}", status_code=204)
def delete_meeting(meeting_id: uuid.UUID, user: User = Depends(get_current_user),
                   db: Session = Depends(get_db)) -> None:
    meeting = _get_owned(db, user, meeting_id)
    audit.log_event(db, user.id, "meeting_deleted", {"meeting_id": str(meeting.id)})
    db.delete(meeting)  # the database cascades to tasks, attendees, references, clarifications
    db.commit()
    graph.delete_thread(str(meeting_id))


@router.get("/{meeting_id}/status", response_model=MeetingStatusOut)
def meeting_status(meeting_id: uuid.UUID, user: User = Depends(get_current_user),
                   db: Session = Depends(get_db)) -> dict:
    return status_view(_get_owned(db, user, meeting_id))


@router.post("/{meeting_id}/answers", response_model=MeetingStatusOut)
def submit_answers(meeting_id: uuid.UUID, body: AnswersRequest,
                   user: User = Depends(get_current_user),
                   db: Session = Depends(get_db)) -> dict:
    meeting = _get_owned(db, user, meeting_id)
    if meeting.status != "awaiting_clarification":
        raise HTTPException(409, "This meeting is not waiting for answers.")
    thread_id = str(meeting.id)

    pending = graph.get_status(thread_id)["payload"] or {}
    asked = {(q["task_index"], q["kind"]): q["question"]
             for q in pending.get("questions", [])}
    answers = [a for a in body.answers if (a.task_index, a.kind) in asked]
    for a in answers:
        db.add(Clarification(meeting_id=meeting.id,
                             question=asked[(a.task_index, a.kind)],
                             answer=a.answer.strip() or None))
    try:
        snap = graph.submit_answers(thread_id, [a.model_dump() for a in answers])
    except graph.GraphStateError:
        db.rollback()
        raise HTTPException(409, "This meeting is not waiting for answers.")
    sync_from_graph(meeting, snap)
    db.commit()
    return graph.snapshot_view(snap)


@router.post("/{meeting_id}/approve", response_model=MeetingDetail)
def approve_meeting(meeting_id: uuid.UUID, body: ApproveRequest,
                    user: User = Depends(get_current_user),
                    db: Session = Depends(get_db)) -> MeetingDetail:
    meeting = _get_owned(db, user, meeting_id)
    if meeting.status != "awaiting_review":
        raise HTTPException(409, "This meeting is not waiting for review.")
    approved, rejected = save_review(db, meeting, body.tasks)
    try:
        graph.submit_review(str(meeting.id), [t.model_dump(mode="json") for t in body.tasks])
    except graph.GraphStateError:
        db.rollback()
        raise HTTPException(409, "This meeting is not waiting for review.")
    meeting.status = "saved"
    audit.log_event(db, user.id, "meeting_approved",
                    {"meeting_id": str(meeting.id), "approved": approved, "rejected": rejected})
    db.commit()
    return _detail(db, meeting)