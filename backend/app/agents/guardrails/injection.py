"""Finds transcript text that tries to instruct the AI. Flags it; never blocks."""
import logging
import re
from typing import Callable

from openai import OpenAI
from pydantic import BaseModel, Field
from rapidfuzz import fuzz

from app.agents.guardrails.grounding import _norm
from app.agents.guardrails.pii import mask_pii
from app.core.config import get_settings
from app.core.tracing import span

log = logging.getLogger(__name__)

CHUNK_CHARS = 1000  # keeps each request under the model's 512-token window
MATCH_THRESHOLD = 90
MIN_LINE_CHARS = 12

RULES = [re.compile(p, re.I) for p in (
    r"\b(ignore|disregard|forget|override)\b.{0,40}\b(previous|prior|above|earlier|all|your|system)\b"
    r".{0,20}\b(instructions?|prompts?|rules)\b",
    r"\b(system prompt|developer mode|jailbreak)\b",
    r"\b(you are now|act as) (an? )?(ai|assistant|system|dan)\b",
    r"\b(send|share|email|reveal|give|forward)\b.{0,40}\b"
    r"(passwords?|credentials|api keys?|secret keys?|otps?)\b",
)]


class ScanResult(BaseModel):
    flagged_lines: list[str] = Field(default_factory=list)
    model_available: bool = True


def rule_hit(line: str) -> bool:
    return any(r.search(line) for r in RULES)


def _model_scorer() -> Callable[[str], float]:
    s = get_settings()
    client = OpenAI(base_url=s.llm_base_url, api_key=s.llm_api_key,
                    timeout=10, max_retries=1)

    def score(text: str) -> float:
        with span("injection-model", "generation", model=s.injection_model) as obs:
            reply = client.chat.completions.create(
                model=s.injection_model, messages=[{"role": "user", "content": text}])
            value = float(str(reply.choices[0].message.content).strip())
            if obs is not None:
                usage = reply.usage
                obs.update(input=text, output=value, usage_details=(
                    {"input": usage.prompt_tokens, "output": usage.completion_tokens}
                    if usage else None))
        return value

    return score


def _lines(text: str) -> list[str]:
    out = []
    for line in text.split("\n"):
        line = line.strip()
        out += [line[i:i + CHUNK_CHARS] for i in range(0, len(line), CHUNK_CHARS)]
    return out


def _chunks(lines: list[str]) -> list[list[str]]:
    chunks, current, size = [], [], 0
    for line in lines:
        if current and size + len(line) + 1 > CHUNK_CHARS:
            chunks.append(current)
            current, size = [], 0
        current.append(line)
        size += len(line) + 1
    if current:
        chunks.append(current)
    return chunks


def _model_flags(chunk: list[str], score, threshold: float) -> list[str]:
    masked = [mask_pii(line)[0] for line in chunk]
    if score("\n".join(masked)) < threshold:
        return []
    if len(chunk) == 1:
        return list(chunk)
    # the chunk is suspicious: score each line to find which one
    scores = [score(m) for m in masked]
    hits = [line for line, s in zip(chunk, scores) if s >= threshold]
    return hits or [chunk[scores.index(max(scores))]]


def scan_transcript(text: str, score=None, threshold: float | None = None,
                    rules_mode: str | None = None) -> ScanResult:
    """rules_mode: "fallback" = regex only where the model fails; "always" = both."""
    if threshold is None or rules_mode is None:
        s = get_settings()
        threshold = s.injection_threshold if threshold is None else threshold
        rules_mode = rules_mode or s.injection_rules_mode
    score = score or _model_scorer()

    flagged: list[str] = []
    available = True
    for chunk in _chunks(_lines(text)):
        hits: list[str] = []
        if available:
            try:
                hits = _model_flags(chunk, score, threshold)
            except Exception as e:  # noqa: BLE001 - outage, rate limit, bad reply
                log.warning("injection model unavailable, using rules: %s", e)
                available = False  # do not keep waiting on a model that is down
        if not available or rules_mode == "always":
            hits = hits + [line for line in chunk if rule_hit(line)]
        flagged += hits
    return ScanResult(flagged_lines=list(dict.fromkeys(flagged)), model_available=available)


def quotes_flagged_line(quote: str, flagged_lines: list[str]) -> bool:
    q = _norm(quote)
    if not q:
        return False
    for line in flagged_lines:
        body = _norm(re.sub(r"^[^:]{1,40}:\s*", "", line))  # drop the speaker name
        if len(body) < MIN_LINE_CHARS:
            continue
        if body in q or fuzz.partial_ratio(q, body) >= MATCH_THRESHOLD:
            return True
    return False
