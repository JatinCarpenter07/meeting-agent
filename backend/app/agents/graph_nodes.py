from langgraph.types import interrupt

from app.agents.guardrails.grounding import check_tasks
from app.agents.nodes.clarifier import build_questions
from app.agents.nodes.date_resolver import resolve_deadline
from app.agents.nodes.owner_resolver import resolve_owner
from app.agents.nodes.summarizer import summarize_meeting
from app.agents.pipeline import extract_stage, resolve_drafts
from app.agents.state import GraphState
from app.domain.schemas import ExtractedTask, TaskDraft, Transcript
from app.services.reference_context import build_reference_context
from app.agents.guardrails.injection import quotes_flagged_line, scan_transcript


def _dump(items) -> list[dict]:
    return [i.model_dump(mode="json") if hasattr(i, "model_dump") else i for i in items]


def _transcript(state: GraphState) -> Transcript:
    return Transcript.model_validate(state["transcript"])


def load_context(state: GraphState) -> dict:
    context = build_reference_context(state.get("user_id"), state.get("reference_ids") or [])
    return {"reference_context": context}


def extract(state: GraphState) -> dict:
    return {"extracted": _dump(extract_stage(_transcript(state),
                                             state.get("reference_context", "")))}


def guardrails(state: GraphState) -> dict:
    transcript = _transcript(state)
    extracted = [ExtractedTask.model_validate(d) for d in state["extracted"]]
    kept, rejected = check_tasks(extracted, transcript.text)
    return {"extracted": _dump(kept), "rejected": _dump(rejected)}

def injection_check(state: GraphState) -> dict:
    result = scan_transcript(_transcript(state).text)
    notice = ("" if result.model_available else
              "The AI injection check was unavailable, so only simple pattern rules were used.")
    return {"flagged_lines": result.flagged_lines, "scan_notice": notice}

def resolve(state: GraphState) -> dict:
    kept = [ExtractedTask.model_validate(d) for d in state["extracted"]]
    drafts = resolve_drafts(kept, _transcript(state))
    flagged = state.get("flagged_lines") or []
    for d in drafts:
        d.flagged = quotes_flagged_line(d.source_quote, flagged)
    return {"tasks": _dump(drafts)}

def clarify(state: GraphState) -> dict:
    drafts = [TaskDraft.model_validate(d) for d in state["tasks"]]
    return {"questions": _dump(build_questions(drafts, _transcript(state).attendees))}


def ask_user(state: GraphState) -> dict:
    # PAUSE 1: the graph stops here until the user answers.
    answers = interrupt({"type": "clarification", "questions": state["questions"]})
    return {"answers": answers}


def apply_answers(state: GraphState) -> dict:
    transcript = _transcript(state)
    drafts = [TaskDraft.model_validate(d) for d in state["tasks"]]
    for a in state.get("answers") or []:
        text = (a.get("answer") or "").strip()
        i = a.get("task_index")
        if not text or not isinstance(i, int) or not 0 <= i < len(drafts):
            continue
        d = drafts[i]
        kind = a.get("kind")
        if kind == "owner":
            owner = resolve_owner(text, transcript.attendees)
            d.owner_name = text
            d.owner_inferred = False
            d.owner_status = owner.status
            d.owner_member = owner.name
            d.owner_member_id = owner.member_id
            d.owner_candidates = owner.candidates
        elif kind == "deadline":
            deadline, status = resolve_deadline(text, transcript.meeting_date)
            d.deadline_text = text
            d.deadline = deadline
            d.deadline_status = status
        elif kind == "vague":
            d.description = f"{d.description} {text}".strip() if d.description else text
    return {"tasks": _dump(drafts)}


def summarize(state: GraphState) -> dict:
    return {"summary": summarize_meeting(_transcript(state))}


def review(state: GraphState) -> dict:
    # PAUSE 2: the user edits, approves or rejects each task.
    edited = interrupt({"type": "review", "tasks": state["tasks"],
                        "summary": state.get("summary", "")})
    return {"approved_tasks": [t for t in edited if t.get("approved", True)]}