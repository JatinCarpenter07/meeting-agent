from datetime import date

from fastapi import APIRouter, HTTPException
from fastapi.concurrency import run_in_threadpool
from pydantic import BaseModel, Field

from app.agents.llm import LLMError
from app.agents.nodes.date_resolver import today_ist
from app.agents.pipeline import run_pipeline
from app.core.config import get_settings
from app.domain.schemas import PipelineResult
from app.providers import registry

router = APIRouter(prefix="/guest", tags=["guest"])


class GuestConvertRequest(BaseModel):
    title: str = "Untitled meeting"
    meeting_date: date | None = None
    transcript: str
    attendees: list[str] = Field(default_factory=list)


@router.post("/convert", response_model=PipelineResult)
async def convert(body: GuestConvertRequest) -> PipelineResult:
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
        return await run_in_threadpool(run_pipeline, transcript)
    except LLMError:
        raise HTTPException(502, "The language model is unavailable right now. Please try again.")