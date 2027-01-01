
import uuid

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.api.exports import _members, _saved_meeting
from app.db.models import Task, User
from app.db.session import get_db
from app.domain.notify_schemas import NotifyPreview, NotifyRequest, NotifyResponse
from app.services import notification_service as notifications
from app.services.email_content import build_email
from app.core.tracing import meeting_trace

router = APIRouter(prefix="/meetings/{meeting_id}/notify", tags=["notify"])


def _plan(db: Session, user: User, meeting_id: uuid.UUID, body: NotifyRequest):
    meeting = _saved_meeting(db, user, meeting_id)
    tasks = {t.id: t for t in db.scalars(select(Task).where(
        Task.meeting_id == meeting.id, Task.status == "approved"))}
    try:
        plan = notifications.plan_recipients(body.recipients, _members(db, user), tasks)
    except notifications.NotifyError as e:
        raise HTTPException(e.status, str(e))
    return meeting, plan


@router.post("/preview", response_model=NotifyPreview)
def preview(meeting_id: uuid.UUID, body: NotifyRequest,
            user: User = Depends(get_current_user), db: Session = Depends(get_db)) -> dict:
    meeting, plan = _plan(db, user, meeting_id, body)
    done = notifications.already_sent(db, meeting.id)
    messages = []
    for member, tasks in plan:
        msg = build_email(member.name, meeting, tasks, user.name, user.email,
                          body.include_summary)
        messages.append({"member_id": member.id, "name": member.name, "email": member.email,
                         "subject": msg.subject, "body_text": msg.body_text,
                         "notify_enabled": member.notify_enabled,
                         "already_sent": member.id in done})
    return {"messages": messages}


@router.post("", response_model=NotifyResponse)
def notify(meeting_id: uuid.UUID, body: NotifyRequest,
           user: User = Depends(get_current_user), db: Session = Depends(get_db)) -> dict:
    meeting, plan = _plan(db, user, meeting_id, body)
    try:
        with meeting_trace(meeting.id, "email"):
            results = notifications.send_notifications(
                db, user, meeting, plan, body.include_summary, body.resend)
    except notifications.NotifyError as e:
        raise HTTPException(e.status, str(e))
    return {"results": results}
