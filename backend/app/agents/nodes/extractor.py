from rapidfuzz import fuzz

from app.agents.llm import structured_call
from app.agents.prompts.extract import EXTRACT_SYSTEM, build_user_prompt
from app.domain.schemas import ExtractedTask, ExtractionResult, Transcript

CHUNK_CHARS = 6000


def chunk_text(text: str, max_chars: int = CHUNK_CHARS) -> list[str]:
    chunks, current = [], ""
    for line in text.split("\n"):
        if current and len(current) + len(line) + 1 > max_chars:
            chunks.append(current)
            current = ""
        current += line + "\n"
    if current.strip():
        chunks.append(current)
    return chunks


def dedupe(tasks: list[ExtractedTask]) -> list[ExtractedTask]:
    kept: list[ExtractedTask] = []
    for t in tasks:
        duplicate = any(fuzz.token_sort_ratio(t.title.lower(), k.title.lower()) >= 85
                        for k in kept)
        if not duplicate:
            kept.append(t)
    return kept


def extract_tasks(masked_text: str, transcript: Transcript,
                  reference_context: str = "") -> list[ExtractedTask]:
    tasks: list[ExtractedTask] = []
    for chunk in chunk_text(masked_text):
        result = structured_call(ExtractionResult, EXTRACT_SYSTEM,
                                 build_user_prompt(chunk, transcript, reference_context))
        tasks.extend(result.tasks)
    return dedupe(tasks)