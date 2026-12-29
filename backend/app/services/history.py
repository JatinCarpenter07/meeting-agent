"""Read-only export and email history."""
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.db.models import Meeting, Notification, Task, TaskExport

DELETED = "Deleted member"


def summaries(db: Session, user_id, names: dict) -> dict:
    """{meeting_id: {"todoist": n, "emailed_to": [names]}} for the user's meetings."""
    out: dict = {}

    def entry(meeting_id):
        return out.setdefault(str(meeting_id), {"todoist": 0, "emailed_to": []})

    exports = (select(Task.meeting_id, func.count())
               .join(TaskExport, TaskExport.task_id == Task.id)
               .join(Meeting, Meeting.id == Task.meeting_id)
               .where(Meeting.user_id == user_id, TaskExport.provider_key == "todoist",
                      TaskExport.status == "created")
               .group_by(Task.meeting_id))
    for meeting_id, count in db.execute(exports):
        entry(meeting_id)["todoist"] = count

    emails = (select(Notification.meeting_id, Notification.member_id)
              .join(Meeting, Meeting.id == Notification.meeting_id)
              .where(Meeting.user_id == user_id, Notification.status == "sent")
              .distinct())
    for meeting_id, member_id in db.execute(emails):
        entry(meeting_id)["emailed_to"].append(names.get(member_id, DELETED))
    for item in out.values():
        item["emailed_to"].sort()
    return out


def detail(db: Session, meeting_id, names: dict) -> dict:
    """The caller must already have checked that the meeting belongs to the user."""
    exports = db.execute(
        select(Task.title, TaskExport.status, TaskExport.external_url)
        .join(TaskExport, TaskExport.task_id == Task.id)
        .where(Task.meeting_id == meeting_id).order_by(Task.created_at))
    emails = db.scalars(select(Notification).where(Notification.meeting_id == meeting_id)
                        .order_by(Notification.sent_at))
    return {
        "exports": [{"task": title, "status": status, "url": url}
                    for title, status, url in exports],
        "emails": [{"name": names.get(n.member_id, DELETED), "status": n.status,
                    "tasks": len(n.task_ids),
                    "sent_at": n.sent_at.isoformat() if n.sent_at else None,
                    "error": n.error} for n in emails]}
