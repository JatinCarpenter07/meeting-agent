"""Emails each member only their own tasks. Recipients are always saved members."""
import asyncio
import logging
from datetime import datetime, timedelta, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import AuditEvent, Notification, User
from app.providers import registry
from app.providers.base import Recipient, SendResult
from app.services import audit
from app.services.email_content import build_email

log = logging.getLogger(__name__)

MAX_RECIPIENTS = 20
DAILY_LIMIT = 100  # emails per user in any 24 hours
QUOTA_EVENT = "email_send_started"  # audit rows survive meeting deletion
BLOCKS_RESEND = ("sent", "pending", "unknown")


class NotifyError(RuntimeError):
    def __init__(self, message: str, status: int = 422):
        super().__init__(message)
        self.status = status


def plan_recipients(recipients, members: dict, tasks: dict) -> list[tuple]:
    """Validates the request. members: the user's own, by id. tasks: the meeting's
    approved tasks, by id. Returns [(member, [tasks])]."""
    if len(recipients) > MAX_RECIPIENTS:
        raise NotifyError(f"You can email at most {MAX_RECIPIENTS} people at once.")
    plan, seen_members, seen_tasks = [], set(), set()
    for r in recipients:
        member = members.get(r.member_id)
        if member is None:
            raise NotifyError("A recipient is not one of your members.")
        if r.member_id in seen_members:
            raise NotifyError("A member is listed twice.")
        seen_members.add(r.member_id)
        own = []
        for task_id in dict.fromkeys(r.task_ids):
            if task_id not in tasks:
                raise NotifyError("Only approved tasks of this meeting can be emailed.")
            if task_id in seen_tasks:
                raise NotifyError("A task is assigned to two people.")
            seen_tasks.add(task_id)
            own.append(tasks[task_id])
        plan.append((member, own))
    return plan


def already_sent(db: Session, meeting_id) -> set:
    return set(db.scalars(select(Notification.member_id).where(
        Notification.meeting_id == meeting_id, Notification.channel == "email",
        Notification.status.in_(BLOCKS_RESEND))))


def _used_quota(db: Session, user_id) -> int:
    since = datetime.now(timezone.utc) - timedelta(hours=24)
    events = db.scalars(select(AuditEvent).where(
        AuditEvent.user_id == user_id, AuditEvent.event_type == QUOTA_EVENT,
        AuditEvent.created_at >= since))
    return sum(e.payload.get("count", 0) for e in events)


def send_notifications(db: Session, user, meeting, plan: list[tuple],
                       include_summary: bool = False, resend: bool = False) -> list[dict]:
    # one send at a time per user, so two clicks cannot both pass the checks
    db.execute(select(User.id).where(User.id == user.id).with_for_update())
    done = set() if resend else already_sent(db, meeting.id)
    results, queue = [], []
    for member, tasks in plan:
        result = {"member_id": member.id, "name": member.name, "status": "skipped",
                  "message": None}
        results.append(result)
        if not member.notify_enabled:
            result["message"] = "Email notifications are turned off for this member."
        elif member.id in done:
            result["message"] = "Already emailed for this meeting."
        else:
            queue.append((member, tasks, result))

    if _used_quota(db, user.id) + len(queue) > DAILY_LIMIT:
        db.rollback()
        raise NotifyError(f"Daily limit of {DAILY_LIMIT} emails reached. Try again later.", 429)

    # record the intent BEFORE sending, then release the lock
    rows = []
    for member, tasks, _ in queue:
        row = Notification(meeting_id=meeting.id, member_id=member.id, channel="email",
                           task_ids=[str(t.id) for t in tasks], status="pending")
        db.add(row)
        rows.append(row)
    if queue:
        audit.log_event(db, user.id, QUOTA_EVENT,
                        {"meeting_id": str(meeting.id), "count": len(queue)})
    db.commit()

    provider = registry.get_notify("email")
    for row, (member, tasks, result) in zip(rows, queue):  # one failure never stops the rest
        try:
            message = build_email(member.name, meeting, tasks, user.name, user.email,
                                  include_summary)
            outcome = asyncio.run(provider.send(
                Recipient(name=member.name, email=member.email), message))
        except Exception:  # noqa: BLE001
            log.exception("email for meeting %s failed", meeting.id)
            outcome = SendResult(ok=False, unknown=True, error="The send did not finish.")
        row.status = "sent" if outcome.ok else ("unknown" if outcome.unknown else "failed")
        row.error = outcome.error
        row.sent_at = datetime.now(timezone.utc) if outcome.ok else None
        db.commit()
        result.update(status=row.status, message=outcome.error)

    if queue:
        sent = sum(r["status"] == "sent" for r in results)
        audit.log_event(db, user.id, "email_sent",
                        {"meeting_id": str(meeting.id), "sent": sent,
                         "not_sent": len(queue) - sent})
        db.commit()
    return results
