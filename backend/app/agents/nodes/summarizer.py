import logging

from app.agents.guardrails.pii import mask_pii, unmask_text
from app.agents.llm import LLMError, structured_call
from app.agents.prompts.summarize import SUMMARY_SYSTEM, build_summary_prompt
from app.domain.schemas import SummaryResult, Transcript

log = logging.getLogger(__name__)


def summarize_meeting(transcript: Transcript) -> str:
    """Returns the summary (with a Decisions list), or "" if the LLM is unavailable."""
    masked, mapping = mask_pii(transcript.text)
    try:
        result = structured_call(SummaryResult, SUMMARY_SYSTEM,
                                 build_summary_prompt(masked, transcript))
    except LLMError:
        log.warning("summary skipped: the LLM call failed")
        return ""
    text = unmask_text(result.summary.strip(), mapping)
    decisions = [unmask_text(d.strip(), mapping) for d in result.decisions if d.strip()]
    if decisions:
        text += "\n\nDecisions:\n" + "\n".join(f"- {d}" for d in decisions)
    return text