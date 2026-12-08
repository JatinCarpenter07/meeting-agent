from app.agents.guardrails.grounding import check_tasks
from app.agents.guardrails.pii import mask_pii, unmask_text
from app.agents.nodes.clarifier import build_questions
from app.agents.nodes.date_resolver import resolve_deadline
from app.agents.nodes.extractor import extract_tasks
from app.agents.nodes.owner_resolver import resolve_owner
from app.domain.schemas import ExtractedTask, PipelineResult, TaskDraft, Transcript

TEXT_FIELDS = ("title", "description", "owner_name", "deadline_text", "source_quote")


def _unmask_task(t: ExtractedTask, mapping: dict[str, str]) -> ExtractedTask:
    return t.model_copy(update={f: unmask_text(getattr(t, f), mapping) for f in TEXT_FIELDS})


def extract_stage(transcript: Transcript, reference_context: str = "") -> list[ExtractedTask]:
    """Mask PII, call the LLM, then map placeholders back to the real values."""
    masked, mapping = mask_pii(transcript.text)
    masked_ref = mask_pii(reference_context)[0] if reference_context else ""
    return [_unmask_task(t, mapping)
            for t in extract_tasks(masked, transcript, masked_ref)]


def resolve_drafts(kept: list[ExtractedTask], transcript: Transcript) -> list[TaskDraft]:
    """Resolve owners and dates in plain code (the LLM never does this)."""
    drafts: list[TaskDraft] = []
    for t in kept:
        owner = resolve_owner(t.owner_name, transcript.attendees)
        deadline, deadline_status = resolve_deadline(t.deadline_text, transcript.meeting_date)
        drafts.append(TaskDraft(
            title=t.title, description=t.description, owner_name=t.owner_name,
            owner_status=owner.status, owner_member=owner.name,
            owner_member_id=owner.member_id, owner_candidates=owner.candidates,
            owner_inferred=t.owner_inferred, deadline_text=t.deadline_text,
            deadline=deadline, deadline_status=deadline_status,
            priority=t.priority, source_quote=t.source_quote))
    return drafts


def run_pipeline(transcript: Transcript) -> PipelineResult:
    extracted = extract_stage(transcript)
    # guardrails: drop invented tasks (quote must exist in the ORIGINAL transcript)
    kept, rejected = check_tasks(extracted, transcript.text)
    drafts = resolve_drafts(kept, transcript)
    # ask about what is missing or unclear
    questions = build_questions(drafts, transcript.attendees)
    return PipelineResult(tasks=drafts, rejected=rejected, questions=questions)