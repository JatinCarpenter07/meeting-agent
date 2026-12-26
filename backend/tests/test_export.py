"""Uses an in-memory SQLite database and a fake Todoist: no network."""
import uuid
from datetime import date
from types import SimpleNamespace

import pytest
from fastapi import HTTPException
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.api.meetings import _get_owned
from app.db.models import Meeting, Task, TaskExport
from app.providers.base import Assignee, ExternalRef, ProviderError
from app.services import export_service

USER = uuid.uuid4()
MEETING = SimpleNamespace(id=uuid.uuid4(), title="Sync", meeting_date=date(2026, 12, 1))


@pytest.fixture
def db():
    engine = create_engine("sqlite://")
    for model in (Meeting, Task, TaskExport):
        model.__table__.create(engine)
    with Session(engine, expire_on_commit=False, autoflush=False) as session:
        yield session


def add_task(db, title="T", status="approved", owner=None):
    task = Task(meeting_id=MEETING.id, title=title, status=status, owner_name_raw=owner,
                priority="high", source_quote="q")
    db.add(task)
    db.commit()
    return task


def fake_todoist(monkeypatch, error=None):
    """Records every create call. error: raise this instead."""
    calls = []

    class Provider:
        async def create_task(self, conn, container_id, draft, assignee_id):
            calls.append(draft)
            if error:
                raise error
            return ExternalRef(external_id="x1", external_url="http://t/x1")

    import asyncio
    monkeypatch.setattr(export_service, "call_with_refresh",
                        lambda db, user, key, action: asyncio.run(action(Provider(), None)))
    return calls


def run(db, tasks, people=(), **kwargs):
    return export_service.export_tasks(db, USER, MEETING, "todoist", "p1", tasks, {},
                                       list(people), {}, **kwargs)


def test_second_export_creates_nothing(db, monkeypatch):
    task, calls = add_task(db), fake_todoist(monkeypatch)
    assert run(db, [task])[0]["status"] == "created"
    assert run(db, [task])[0]["status"] == "skipped"
    assert len(calls) == 1
    assert run(db, [task], re_export=True)[0]["status"] == "created"
    assert len(calls) == 2


def test_failed_task_can_be_retried(db, monkeypatch):
    task = add_task(db)
    fake_todoist(monkeypatch, ProviderError("ERROR", "boom"))
    assert run(db, [task])[0]["status"] == "failed"
    fake_todoist(monkeypatch)
    assert run(db, [task])[0]["status"] == "created"


def test_timeout_is_not_retried_without_confirmation(db, monkeypatch):
    task = add_task(db)
    fake_todoist(monkeypatch, ProviderError("TIMEOUT", "no answer"))
    assert run(db, [task])[0]["status"] == "unknown"
    calls = fake_todoist(monkeypatch)
    assert run(db, [task])[0]["status"] == "skipped"
    assert calls == []


def test_plan_limit_stops_the_rest(db, monkeypatch):
    tasks = [add_task(db, "a"), add_task(db, "b")]
    calls = fake_todoist(monkeypatch, ProviderError("LIMIT", "limit"))
    assert [r["status"] for r in run(db, tasks)] == ["failed", "not_attempted"]
    assert len(calls) == 1


def test_owner_who_is_not_a_collaborator(db, monkeypatch):
    task, calls = add_task(db, owner="Meera"), fake_todoist(monkeypatch)
    result = run(db, [task], [Assignee(id="1", name="Rahul", email="r@x.com")])[0]
    assert result["status"] == "created" and "Meera" in result["warning"]
    assert "Owner: Meera" in calls[0].description
    assert "From meeting: Sync (2026-12-01)" in calls[0].description


def test_rejected_tasks_are_never_selected(db):
    good, bad = add_task(db), add_task(db, status="rejected")
    found = export_service.approved_tasks(db, MEETING.id, [good.id, bad.id])
    assert [t.id for t in found] == [good.id]


def test_another_users_meeting_is_404(db):
    meeting = Meeting(user_id=USER, title="m", meeting_date=date(2026, 12, 1),
                      transcript_text="t", status="saved")
    db.add(meeting)
    db.commit()
    assert _get_owned(db, SimpleNamespace(id=USER), meeting.id).id == meeting.id
    with pytest.raises(HTTPException) as info:
        _get_owned(db, SimpleNamespace(id=uuid.uuid4()), meeting.id)
    assert info.value.status_code == 404
