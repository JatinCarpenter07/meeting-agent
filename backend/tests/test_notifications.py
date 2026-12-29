"""In-memory SQLite and a fake email provider: nothing is really sent."""
import uuid
from datetime import date
from types import SimpleNamespace

import pytest
from sqlalchemy import create_engine
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.ext.compiler import compiles
from sqlalchemy.orm import Session

from app.db.models import AuditEvent, Notification, User
from app.domain.notify_schemas import RecipientIn
from app.providers.base import SendResult
from app.services import notification_service as service


@compiles(JSONB, "sqlite")
def _jsonb_on_sqlite(type_, compiler, **kw):
    return "JSON"


MEETING = SimpleNamespace(id=uuid.uuid4(), title="Sync", meeting_date=date(2026, 12, 1),
                          summary="Secret summary")
USER = SimpleNamespace(id=uuid.uuid4(), name="Priya", email="priya@example.com")


def member(name, notify=True):
    return SimpleNamespace(id=uuid.uuid4(), name=name, email=f"{name}@example.com",
                           notify_enabled=notify)


def task(title):
    return SimpleNamespace(id=uuid.uuid4(), title=title, deadline=None, priority="high")


def plan_for(*pairs):
    members = {m.id: m for m, _ in pairs}
    tasks = {t.id: t for _, ts in pairs for t in ts}
    body = [RecipientIn(member_id=m.id, task_ids=[t.id for t in ts]) for m, ts in pairs]
    return service.plan_recipients(body, members, tasks)


@pytest.fixture
def db():
    engine = create_engine("sqlite://")
    for model in (User, Notification, AuditEvent):
        model.__table__.create(engine)
    with Session(engine, expire_on_commit=False, autoflush=False) as session:
        yield session


@pytest.fixture
def outbox(monkeypatch):
    sent, failing = {}, set()

    class Provider:
        async def send(self, recipient, message):
            if recipient.name in failing:
                return SendResult(ok=False, error="rejected")
            sent[recipient.name] = message
            return SendResult(ok=True)

    monkeypatch.setattr(service.registry, "get_notify", lambda key: Provider())
    return SimpleNamespace(sent=sent, failing=failing)


def statuses(results):
    return [r["status"] for r in results]


def test_each_member_gets_only_their_own_tasks(db, outbox):
    plan = plan_for((member("Rahul"), [task("Budget")]), (member("Anita"), [task("Slides")]))
    assert statuses(service.send_notifications(db, USER, MEETING, plan)) == ["sent", "sent"]
    rahul = outbox.sent["Rahul"]
    assert "Budget" in rahul.body_text and "Slides" not in rahul.body_text + rahul.body_html
    assert "Secret summary" not in rahul.body_text


def test_unknown_member_task_or_shared_task_is_refused():
    rahul, anita, budget = member("Rahul"), member("Anita"), task("Budget")
    stranger = [RecipientIn(member_id=uuid.uuid4(), task_ids=[budget.id])]
    with pytest.raises(service.NotifyError, match="not one of your members"):
        service.plan_recipients(stranger, {}, {budget.id: budget})
    with pytest.raises(service.NotifyError, match="approved"):
        service.plan_recipients([RecipientIn(member_id=rahul.id, task_ids=[uuid.uuid4()])],
                                {rahul.id: rahul}, {})
    with pytest.raises(service.NotifyError, match="two people"):
        plan_for((rahul, [budget]), (anita, [budget]))


def test_one_failure_does_not_block_the_others(db, outbox):
    outbox.failing.add("Rahul")
    plan = plan_for((member("Rahul"), [task("A")]), (member("Anita"), [task("B")]))
    assert statuses(service.send_notifications(db, USER, MEETING, plan)) == ["failed", "sent"]


def test_no_second_email_without_resend(db, outbox):
    plan = plan_for((member("Rahul"), [task("A")]))
    service.send_notifications(db, USER, MEETING, plan)
    assert statuses(service.send_notifications(db, USER, MEETING, plan)) == ["skipped"]
    assert statuses(service.send_notifications(db, USER, MEETING, plan, resend=True)) == ["sent"]


def test_member_with_notifications_off_is_skipped(db, outbox):
    plan = plan_for((member("Rahul", notify=False), [task("A")]))
    assert statuses(service.send_notifications(db, USER, MEETING, plan)) == ["skipped"]
    assert outbox.sent == {}


def test_daily_limit(db, outbox, monkeypatch):
    monkeypatch.setattr(service, "DAILY_LIMIT", 1)
    service.send_notifications(db, USER, MEETING, plan_for((member("A"), [task("x")])))
    with pytest.raises(service.NotifyError, match="Daily limit"):
        service.send_notifications(db, USER, MEETING, plan_for((member("B"), [task("y")])))
    assert list(outbox.sent) == ["A"]
