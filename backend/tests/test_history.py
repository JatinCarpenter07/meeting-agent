"""In-memory SQLite: checks that history never shows another user's meetings."""
import uuid
from datetime import date

import pytest
from sqlalchemy import create_engine
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.ext.compiler import compiles
from sqlalchemy.orm import Session

from app.db.models import Meeting, Notification, Task, TaskExport
from app.services import history


@compiles(JSONB, "sqlite")
def _jsonb_on_sqlite(type_, compiler, **kw):
    return "JSON"


@pytest.fixture
def db():
    engine = create_engine("sqlite://")
    for model in (Meeting, Task, TaskExport, Notification):
        model.__table__.create(engine)
    with Session(engine, expire_on_commit=False) as session:
        yield session


def seed(db, user_id, member_id):
    meeting = Meeting(user_id=user_id, title="m", meeting_date=date(2026, 12, 1),
                      transcript_text="t", status="saved")
    db.add(meeting)
    db.commit()
    task = Task(meeting_id=meeting.id, title="Budget", source_quote="q", status="approved",
                priority="high")
    db.add(task)
    db.commit()
    db.add_all([
        TaskExport(task_id=task.id, provider_key="todoist", status="created"),
        Notification(meeting_id=meeting.id, member_id=member_id, channel="email",
                     task_ids=[str(task.id)], status="sent")])
    db.commit()
    return meeting


def test_summaries_only_cover_your_own_meetings(db):
    me, other, rahul = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
    mine = seed(db, me, rahul)
    seed(db, other, rahul)
    result = history.summaries(db, me, {rahul: "Rahul"})
    assert result == {str(mine.id): {"todoist": 1, "emailed_to": ["Rahul"]}}


def test_detail_lists_exports_and_emails(db):
    me = uuid.uuid4()
    meeting = seed(db, me, uuid.uuid4())
    result = history.detail(db, meeting.id, {})
    assert result["exports"][0]["task"] == "Budget"
    assert result["emails"][0]["name"] == "Deleted member"
    assert result["emails"][0]["tasks"] == 1
