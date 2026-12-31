import uuid
from datetime import date, datetime, timedelta, timezone

from fastapi import APIRouter, HTTPException
from fastapi.concurrency import run_in_threadpool
from pydantic import BaseModel, Field

from app.agents import graph
from app.agents.llm import LLMError
from app.agents.nodes.date_resolver import today_ist
from app.core.config import get_settings
from app.db.models import GuestSession
from app.db.session import SessionLocal
from app.domain.meeting_schemas import AnswersRequest
from app.domain.schemas import PipelineResult, Transcript
from app.providers import registry
from app.services.guest_sessions import discard_session, purge_expired_sessions

router = APIRouter(prefix="/guest", tags=["guest"])


class GuestConvertRequest(BaseModel):
    title: str = "Untitled meeting"
    meeting_date: date | None = None
    transcript: str
    attendees: list[str] = Field(default_factory=list)


class GuestResult(PipelineResult):
    session_id: str
    status: str
    summary: str = ""
    flagged_lines: list[str] = Field(default_factory=list)
    scan_notice: str = ""


def _result(session_id, snap: dict) -> GuestResult:
    view = graph.snapshot_view(snap)
    return GuestResult(session_id=str(session_id), status=view["status"],
                       tasks=view["tasks"], rejected=view["rejected"],flagged_lines=view["flagged_lines"], scan_notice=view["scan_notice"],questions=view["questions"], summary=view["summary"])


def _start_session(body: GuestConvertRequest, transcript: Transcript) -> GuestResult:
    purge_expired_sessions()  # FR-5: old guest data is removed on the way in
    expires = datetime.now(timezone.utc) + timedelta(hours=get_settings().guest_session_hours)
    with SessionLocal() as db:
        session = GuestSession(
            expires_at=expires, transcript_text=body.transcript,
            state={"title": transcript.title,
                   "meeting_date": transcript.meeting_date.isoformat()})
        db.add(session)
        db.commit()
        session_id = session.id
    try:
        snap = graph.start(str(session_id), transcript)
    except Exception:
        discard_session(session_id)
        raise
    return _result(session_id, snap)


def _load_session(session_id: uuid.UUID) -> GuestSession:
    with SessionLocal() as db:
        session = db.get(GuestSession, session_id)
    if session is None or session.expires_at < datetime.now(timezone.utc):
        raise HTTPException(404, "Session not found or expired.")
    return session


@router.post("/convert", response_model=GuestResult)
async def convert(body: GuestConvertRequest) -> GuestResult:
    max_chars = get_settings().guest_max_chars
    if not body.transcript.strip():
        raise HTTPException(422, "Transcript is empty.")
    if len(body.transcript) > max_chars:
        raise HTTPException(413, f"Transcript is too long (maximum {max_chars} characters).")

    adapter = registry.get_input("text")
    transcript = await adapter.to_transcript({
        "text": body.transcript, "title": body.title,
        "meeting_date": body.meeting_date or today_ist(),
        "attendees": body.attendees})
    try:
        return await run_in_threadpool(_start_session, body, transcript)
    except LLMError:
        raise HTTPException(502, "The language model is unavailable right now. Please try again.")


@router.post("/{session_id}/answers", response_model=GuestResult)
async def answers(session_id: uuid.UUID, body: AnswersRequest) -> GuestResult:
    await run_in_threadpool(_load_session, session_id)
    try:
        snap = await run_in_threadpool(
            graph.submit_answers, str(session_id), [a.model_dump() for a in body.answers])
    except graph.GraphStateError:
        raise HTTPException(409, "These questions were already answered.")
    return _result(session_id, snap)


@router.get("/{session_id}/result", response_model=GuestResult)
async def result(session_id: uuid.UUID) -> GuestResult:
    await run_in_threadpool(_load_session, session_id)
    snap = await run_in_threadpool(graph.get_status, str(session_id))
    if snap["status"] not in ("awaiting_clarification", "awaiting_review"):
        raise HTTPException(404, "Result is not available.")
    return _result(session_id, snap)