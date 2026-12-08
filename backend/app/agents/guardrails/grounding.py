import re

from rapidfuzz import fuzz

from app.domain.schemas import ExtractedTask, RejectedTask

GROUND_THRESHOLD = 90
MIN_QUOTE_CHARS = 8


def _norm(s: str) -> str:
    s = s.lower().replace("\u2019", "'").replace("\u2018", "'")
    return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9\[\]_ ]+", " ", s)).strip()


def is_grounded(quote: str, transcript: str) -> bool:
    q, t = _norm(quote), _norm(transcript)
    if len(q) < MIN_QUOTE_CHARS:
        return False
    if q in t:
        return True
    return fuzz.partial_ratio(q, t) >= GROUND_THRESHOLD


def check_tasks(tasks: list[ExtractedTask],
                transcript_text: str) -> tuple[list[ExtractedTask], list[RejectedTask]]:
    kept: list[ExtractedTask] = []
    rejected: list[RejectedTask] = []
    for t in tasks:
        title = (t.title or "").strip()
        if not title or len(title) > 300:
            rejected.append(RejectedTask(title=title or "(empty)", source_quote=t.source_quote,
                                         reason="Invalid title"))
            continue
        if not is_grounded(t.source_quote, transcript_text):
            rejected.append(RejectedTask(title=title, source_quote=t.source_quote,
                                         reason="Source quote not found in the transcript"))
            continue
        # The LLM must output names only, never email addresses
        if t.owner_name and "@" in t.owner_name:
            t = t.model_copy(update={"owner_name": None, "owner_inferred": False})
        kept.append(t)
    return kept, rejected