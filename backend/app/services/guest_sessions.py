from datetime import datetime, timezone

from sqlalchemy import delete, select

from app.agents import graph
from app.db.models import GuestSession
from app.db.session import SessionLocal


def discard_session(session_id) -> None:
    graph.delete_thread(str(session_id))
    with SessionLocal() as db:
        db.execute(delete(GuestSession).where(GuestSession.id == session_id))
        db.commit()


def purge_expired_sessions() -> int:
    now = datetime.now(timezone.utc)
    with SessionLocal() as db:
        ids = list(db.scalars(select(GuestSession.id).where(GuestSession.expires_at < now)))
    for session_id in ids:
        discard_session(session_id)
    return len(ids)