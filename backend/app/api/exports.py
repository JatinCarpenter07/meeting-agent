
import uuid

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.api.integrations import _oauth_provider, _provider_errors
from app.api.meetings import _get_owned
from app.db.models import Meeting, Member, Task, TaskExport, User
from app.db.session import get_db
from app.domain.export_schemas import ExportPreview, ExportRequest, ExportResponse
from app.services import audit, export_service
from app.services.integration_service import call_with_refresh
from app.core.tracing import meeting_trace

router = APIRouter(prefix="/meetings/{meeting_id}/exports", tags=["exports"])


def _saved_meeting(db: Session, user: User, meeting_id: uuid.UUID) -> Meeting:
    meeting = _get_owned(db, user, meeting_id)
    if meeting.status != "saved":
        raise HTTPException(409, "Review and save the meeting before exporting.")
    return meeting


def _members(db: Session, user: User) -> dict:
    return {m.id: m for m in db.scalars(select(Member).where(Member.user_id == user.id))}


def _assignees(db: Session, user: User, key: str, container_id: str):
    """Also checks that the project is one of the user's own."""
    containers = call_with_refresh(db, user.id, key, lambda p, c: p.list_containers(c))
    if container_id not in {c.id for c in containers}:
        raise HTTPException(422, "That project was not found.")
    return call_with_refresh(db, user.id, key,
                             lambda p, c: p.list_assignees(c, container_id))


@router.get("/{provider_key}/preview", response_model=ExportPreview)
def preview_export(meeting_id: uuid.UUID, provider_key: str, container_id: str,
                   user: User = Depends(get_current_user),
                   db: Session = Depends(get_db)) -> dict:
    meeting = _saved_meeting(db, user, meeting_id)
    provider = _oauth_provider(provider_key)
    with _provider_errors(provider.display_name):
        assignees = _assignees(db, user, provider_key, container_id)
    members = _members(db, user)
    tasks = list(db.scalars(select(Task).where(
        Task.meeting_id == meeting.id, Task.status == "approved").order_by(Task.created_at)))
    exports = {e.task_id: e for e in db.scalars(select(TaskExport).where(
        TaskExport.provider_key == provider_key,
        TaskExport.task_id.in_([t.id for t in tasks])))}
    rows = []
    for t in tasks:
        member, done = members.get(t.owner_member_id), exports.get(t.id)
        suggested = export_service.suggest_assignee(t, member, assignees)
        rows.append({"task_id": t.id, "title": t.title,
                     "owner": export_service.owner_name(t, member),
                     "deadline": t.deadline, "priority": t.priority,
                     "suggested_assignee_id": suggested.id if suggested else None,
                     "export_status": done.status if done else None,
                     "external_url": done.external_url if done else None})
    return {"assignees": assignees, "tasks": rows}


@router.post("/{provider_key}", response_model=ExportResponse)
def export_meeting(meeting_id: uuid.UUID, provider_key: str, body: ExportRequest,
                   user: User = Depends(get_current_user),
                   db: Session = Depends(get_db)) -> dict:
    meeting = _saved_meeting(db, user, meeting_id)
    provider = _oauth_provider(provider_key)
    task_ids = set(body.task_ids)
    tasks = export_service.approved_tasks(db, meeting.id, task_ids)
    if len(tasks) != len(task_ids):
        raise HTTPException(422, "Only approved tasks of this meeting can be exported.")
    with _provider_errors(provider.display_name):
        assignees = _assignees(db, user, provider_key, body.container_id)
    known = {a.id for a in assignees}
    if any(a is not None and a not in known for a in body.assignees.values()):
        raise HTTPException(422, "An assignee is not a collaborator of this project.")

    with meeting_trace(meeting.id, "export"):
        results = export_service.export_tasks(
            db, user.id, meeting, provider_key, body.container_id, tasks,
            _members(db, user), assignees, body.assignees, body.re_export)

    counts = {s: sum(1 for r in results if r["status"] == s)
              for s in ("created", "skipped", "failed", "unknown", "not_attempted")}
    audit.log_event(db, user.id, "tasks_exported",
                    {"meeting_id": str(meeting.id), "provider": provider_key, **counts})
    db.commit()
    return {"results": results}
