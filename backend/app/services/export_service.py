"""Creates approved tasks in a task tool, at most once each. No LLM is involved."""
import logging

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.db.models import Meeting, Member, Task, TaskExport
from app.domain.schemas import TaskDraft
from app.providers.base import Assignee, OAuthError, ProviderError
from app.services.assignee_match import match_assignee
from app.services.integration_service import NotConnected, call_with_refresh

log = logging.getLogger(__name__)

STOP_CODES = {"LIMIT", "RATE_LIMIT", "UNAUTHORIZED"}  # the next task would fail too
SKIP_MESSAGES = {
    "created": "Already created.",
    "pending": "An earlier export did not finish. Check Todoist before creating it again.",
    "unknown": "Todoist did not confirm an earlier attempt. Check it before creating it again.",
}


def approved_tasks(db: Session, meeting_id, task_ids) -> list[Task]:
    """Only approved tasks of this meeting can ever be exported."""
    return list(db.scalars(
        select(Task).where(Task.meeting_id == meeting_id, Task.status == "approved",
                           Task.id.in_(task_ids)).order_by(Task.created_at)))


def suggest_assignee(task: Task, member: Member | None,
                     assignees: list[Assignee]) -> Assignee | None:
    return match_assignee(member.email if member else None,
                          member.name if member else task.owner_name_raw, assignees)


def owner_name(task: Task, member: Member | None) -> str | None:
    return member.name if member else task.owner_name_raw


def build_description(task: Task, owner: str | None, meeting: Meeting) -> str:
    lines = [task.description or "", f"Owner: {owner}" if owner else "",
             f"From meeting: {meeting.title} ({meeting.meeting_date.isoformat()})"]
    return "\n".join(line for line in lines if line)


def _claim(db: Session, task_id, key: str, re_export: bool):
    """Mark the task as being exported BEFORE calling the tool, and commit.
    Returns (row, previous_status, skip_message)."""
    row = db.scalar(select(TaskExport).where(
        TaskExport.task_id == task_id, TaskExport.provider_key == key).with_for_update())
    previous = row.status if row else None
    if previous in SKIP_MESSAGES and not re_export:
        db.commit()  # releases the lock
        return row, previous, SKIP_MESSAGES[previous]
    if row is None:
        row = TaskExport(task_id=task_id, provider_key=key, status="pending")
        db.add(row)
    else:
        row.status = "pending"
    try:
        db.commit()
    except IntegrityError:  # a second click got there first
        db.rollback()
        return None, previous, "This task is already being exported."
    return row, previous, None


def export_tasks(db: Session, user_id, meeting: Meeting, key: str, container_id: str,
                 tasks: list[Task], members: dict, assignees: list[Assignee],
                 chosen: dict, re_export: bool = False) -> list[dict]:
    """chosen: task id -> assignee id or None. A missing task id means match automatically."""
    by_id = {a.id: a for a in assignees}
    results: list[dict] = []
    stop_reason = None

    for task in tasks:
        result = {"task_id": task.id, "title": task.title, "status": "not_attempted",
                  "message": stop_reason, "url": None, "warning": None}
        results.append(result)
        if stop_reason:
            continue

        row, previous, skip = _claim(db, task.id, key, re_export)
        if skip:
            result.update(status="skipped", message=skip,
                          url=row.external_url if row else None)
            continue

        member = members.get(task.owner_member_id)
        owner = owner_name(task, member)
        if task.id in chosen:
            assignee = by_id.get(chosen[task.id])
        else:
            assignee = suggest_assignee(task, member, assignees)
        if owner and assignee is None:
            result["warning"] = f"Created unassigned. {owner} was not assigned in Todoist."

        draft = TaskDraft(title=task.title, description=build_description(task, owner, meeting),
                          deadline=task.deadline, priority=task.priority,
                          source_quote=task.source_quote)
        try:
            ref = call_with_refresh(
                db, user_id, key, lambda p, c: p.create_task(
                    c, container_id, draft, assignee.id if assignee else None))
        except (ProviderError, NotConnected, OAuthError) as e:
            code = getattr(e, "code", None) if isinstance(e, ProviderError) else None
            status = "unknown" if code == "TIMEOUT" else "failed"
            message = ("Todoist is not connected. Reconnect it in Settings."
                       if isinstance(e, NotConnected) else str(e))
            if status == "unknown":
                message = "Todoist did not confirm. The task may exist, so check there."
            # a failed re-export must not forget that the first task exists
            row.status = "created" if previous == "created" else status
            db.commit()
            result.update(status=status, message=message, warning=None)
            if code in STOP_CODES or not isinstance(e, ProviderError):
                stop_reason = "Not attempted because of the error above."
            continue
        except Exception:
            row.status = "created" if previous == "created" else "unknown"
            db.commit()
            raise

        row.status = "created"
        row.external_id, row.external_url = ref.external_id, ref.external_url
        db.commit()
        result.update(status="created", url=ref.external_url)
    return results
