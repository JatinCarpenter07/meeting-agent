import uuid

from sqlalchemy import select

from app.db.models import Meeting, Task
from app.db.session import SessionLocal

MAX_REFERENCES = 3
MAX_CHARS_PER_MEETING = 1200
MAX_TOTAL_CHARS = 3000  # rough budget, about 750 tokens


def _to_uuids(values) -> list[uuid.UUID]:
    out = []
    for v in values:
        try:
            out.append(uuid.UUID(str(v)))
        except ValueError:
            continue
    return out


def _format_meeting(m: Meeting, tasks: list[Task]) -> str:
    lines = [f"Meeting: {m.title} ({m.meeting_date.isoformat()})"]
    if m.summary:
        lines.append(f"Summary: {m.summary}")
    if tasks:
        lines.append("Approved tasks:")
        for t in tasks:
            extra = ", ".join(x for x in [
                f"owner: {t.owner_name_raw}" if t.owner_name_raw else "",
                f"due: {t.deadline.isoformat()}" if t.deadline else ""] if x)
            lines.append(f"- {t.title}" + (f" ({extra})" if extra else ""))
    return "\n".join(lines)


def build_reference_context(user_id, meeting_ids) -> str:
    """Summaries and approved tasks of the user's own saved meetings. "" if none."""
    owner_ids = _to_uuids([user_id]) if user_id else []
    ids = _to_uuids(meeting_ids or [])
    if not owner_ids or not ids:
        return ""
    blocks: list[str] = []
    total = 0
    with SessionLocal() as db:
        meetings = db.scalars(
            select(Meeting)
            .where(Meeting.id.in_(ids), Meeting.user_id == owner_ids[0],
                   Meeting.status == "saved")
            .order_by(Meeting.meeting_date.desc())
            .limit(MAX_REFERENCES)).all()
        for m in meetings:
            tasks = list(db.scalars(
                select(Task).where(Task.meeting_id == m.id, Task.status == "approved")
                .order_by(Task.created_at)))
            block = _format_meeting(m, tasks)[:MAX_CHARS_PER_MEETING]
            if total + len(block) > MAX_TOTAL_CHARS:
                break
            blocks.append(block)
            total += len(block)
    return "\n\n".join(blocks)