from typing import TypedDict


class GraphState(TypedDict, total=False):
    transcript: dict          # Transcript.model_dump(mode="json")
    reference_context: str    # summaries of referenced meetings (filled in part 2)
    extracted: list[dict]     # ExtractedTask dicts (after grounding: only the kept ones)
    rejected: list[dict]      # RejectedTask dicts
    tasks: list[dict]         # TaskDraft dicts (owners and dates resolved)
    questions: list[dict]     # ClarificationQuestion dicts
    answers: list[dict]       # [{"task_index", "kind", "answer"}]
    approved_tasks: list[dict]  # the final output of the graph