import re
from functools import lru_cache

from langgraph.checkpoint.postgres import PostgresSaver
from langgraph.graph import END, START, StateGraph
from langgraph.types import Command
from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool

from app.agents import graph_nodes as n
from app.agents.state import GraphState
from app.core.config import get_settings
from app.domain.schemas import Transcript
from app.core import tracing
import logging

log = logging.getLogger(__name__)

PAUSE_TO_STATUS = {"clarification": "awaiting_clarification", "review": "awaiting_review"}


class GraphStateError(Exception):
    """The graph is not at the step the caller expected."""


def _psycopg_dsn(url: str) -> str:
    # SQLAlchemy URL (postgresql+psycopg://...) -> plain libpq URL (postgresql://...)
    return re.sub(r"^postgresql\+\w+://", "postgresql://", url)


def route_after_clarify(state: GraphState) -> str:
    return "ask_user" if state.get("questions") else "summarize"


def build_graph(checkpointer):
    g = StateGraph(GraphState)
    for name in ("load_context", "injection_check", "extract", "guardrails",
                 "resolve", "clarify", "apply_answers", "summarize"):
        g.add_node(name, tracing.traced_node(name, getattr(n, name)))
    g.add_node("ask_user", n.ask_user)
    g.add_node("review", n.review)

    g.add_edge(START, "load_context")
    g.add_edge("load_context", "injection_check")
    g.add_edge("injection_check", "extract")
    g.add_edge("extract", "guardrails")
    g.add_edge("guardrails", "resolve")
    g.add_edge("resolve", "clarify")
    g.add_conditional_edges("clarify", route_after_clarify, ["ask_user", "summarize"])
    g.add_edge("ask_user", "apply_answers")
    g.add_edge("apply_answers", "summarize")
    g.add_edge("summarize", "review")
    g.add_edge("review", END)
    return g.compile(checkpointer=checkpointer)

@lru_cache
def get_graph():
    pool = ConnectionPool(
        conninfo=_psycopg_dsn(get_settings().database_url),
        max_size=10,
        open=False,
        kwargs={"autocommit": True, "prepare_threshold": 0, "row_factory": dict_row},
    )
    pool.open(wait=True)
    checkpointer = PostgresSaver(pool)
    checkpointer.setup()  # creates LangGraph's checkpoint tables if missing
    return build_graph(checkpointer)


def _config(thread_id: str) -> dict:
    return {"configurable": {"thread_id": thread_id}}


def get_status(thread_id: str) -> dict:
    """Returns {"status", "payload", "values"}.
    status: not_found | awaiting_clarification | awaiting_review | processing | done"""
    snap = get_graph().get_state(_config(thread_id))
    pending = [i for t in snap.tasks for i in t.interrupts]
    if pending:
        payload = pending[0].value
        return {"status": PAUSE_TO_STATUS[payload["type"]], "payload": payload,
                "values": snap.values}
    if snap.next:
        return {"status": "processing", "payload": None, "values": snap.values}
    if not snap.values:
        return {"status": "not_found", "payload": None, "values": {}}
    return {"status": "done", "payload": None, "values": snap.values}


def start(thread_id: str, transcript: Transcript, user_id: str | None = None,
          reference_ids: list[str] | None = None) -> dict:
    with tracing.meeting_trace(thread_id, "start", hide_text=not user_id):
        get_graph().invoke(
            {"transcript": transcript.model_dump(mode="json"),
             "user_id": user_id or "",
             "reference_ids": reference_ids or []},
            _config(thread_id))
    return get_status(thread_id)


def _resume(thread_id: str, expected: str, value) -> dict:
    current = get_status(thread_id)
    if current["status"] != expected:
        raise GraphStateError(
            f"Expected status '{expected}' but it is '{current['status']}'.")
    step = "answers" if expected == "awaiting_clarification" else "review"
    guest = not current["values"].get("user_id")
    with tracing.meeting_trace(thread_id, step, hide_text=guest):
        get_graph().invoke(Command(resume=value), _config(thread_id))
    return get_status(thread_id)


def submit_answers(thread_id: str, answers: list[dict]) -> dict:
    return _resume(thread_id, "awaiting_clarification", answers)


def submit_review(thread_id: str, tasks: list[dict]) -> dict:
    return _resume(thread_id, "awaiting_review", tasks)

def snapshot_view(snap: dict) -> dict:
    """Flatten a get_status() result into what the API returns to the UI."""
    status = snap["status"]
    payload = snap.get("payload") or {}
    values = snap.get("values") or {}
    view = {"status": status, "questions": [], "tasks": [],
            "rejected": values.get("rejected", []), "summary": ""}
    view["flagged_lines"] = values.get("flagged_lines", [])
    view["scan_notice"] = values.get("scan_notice", "")
    if status == "awaiting_clarification":
        view["questions"] = payload.get("questions", [])
        view["tasks"] = values.get("tasks", [])
    elif status == "awaiting_review":
        view["tasks"] = payload.get("tasks", [])
        view["summary"] = payload.get("summary", "")
    return view


def delete_thread(thread_id: str) -> None:
    """Remove every saved checkpoint of a thread. Best effort."""
    try:
        get_graph().checkpointer.delete_thread(thread_id)
    except Exception:  # noqa: BLE001
        log.warning("could not delete graph thread %s", thread_id, exc_info=True)