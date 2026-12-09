from sqlalchemy.orm import Session

from app.db.models import AuditEvent


def log_event(db: Session, user_id, event_type: str, payload: dict | None = None) -> None:
    db.add(AuditEvent(user_id=user_id, event_type=event_type, payload=payload or {}))