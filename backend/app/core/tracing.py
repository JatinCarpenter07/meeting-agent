"""Langfuse tracing. Does nothing when the keys are empty.
Every traced string is PII-masked here, as a second safety net."""
import logging
from contextlib import contextmanager
from contextvars import ContextVar
from functools import lru_cache, wraps

from langfuse import Langfuse, propagate_attributes
from langfuse.langchain import CallbackHandler

from app.agents.guardrails.pii import mask_pii
from app.core.config import get_settings

log = logging.getLogger(__name__)

_hide_text: ContextVar[bool] = ContextVar("hide_text", default=False)


def _masker(capture_text: bool):
    def mask(*, data, **kwargs):
        if isinstance(data, str):
            if not capture_text or _hide_text.get():
                return "[hidden]"
            return mask_pii(data)[0]
        if isinstance(data, dict):
            return {k: mask(data=v) for k, v in data.items()}
        if isinstance(data, (list, tuple)):
            return [mask(data=v) for v in data]
        if data is None or isinstance(data, (bool, int, float)):
            return data
        if hasattr(data, "model_dump"):
            return mask(data=data.model_dump(mode="json"))
        return "[hidden]"  # unknown object: never send it as it is

    return mask


def _ours_only(span) -> bool:
    # ignore OpenTelemetry spans that other libraries create
    scope = span.instrumentation_scope
    return scope is not None and scope.name.startswith("langfuse")


def build_client(public_key: str, secret_key: str, host: str, capture_text: bool,
                 **extra) -> Langfuse:
    return Langfuse(public_key=public_key, secret_key=secret_key, host=host,
                    mask=_masker(capture_text), should_export_span=_ours_only, **extra)


@lru_cache
def get_client() -> Langfuse | None:
    try:
        s = get_settings()
        if not (s.langfuse_public_key and s.langfuse_secret_key):
            return None
        return build_client(s.langfuse_public_key, s.langfuse_secret_key, s.langfuse_host,
                            s.tracing_capture_text)
    except Exception:  # noqa: BLE001 - tracing must never stop the app
        log.warning("tracing is disabled", exc_info=True)
        return None


@contextmanager
def span(name: str, as_type: str = "span", **kwargs):
    """Yields the observation, or None when tracing is off. Error messages are not sent,
    only the error type."""
    client = get_client()
    if client is None:
        yield None
        return
    error = None
    with client.start_as_current_observation(name=name, as_type=as_type, **kwargs) as obs:
        try:
            yield obs
        except BaseException as e:  # noqa: BLE001 - re-raised below
            error = e
            obs.update(level="ERROR", status_message=type(e).__name__)
    if error is not None:
        raise error


@contextmanager
def meeting_trace(thread_id, step: str, hide_text: bool = False):
    """All steps of one meeting share a trace id derived from its id.
    hide_text: used for guests, whose transcripts must not be kept (FR-5)."""
    if get_client() is None:
        yield
        return
    trace = {"trace_id": Langfuse.create_trace_id(seed=str(thread_id))}
    token = _hide_text.set(hide_text)
    try:
        with propagate_attributes(session_id=str(thread_id), trace_name="meeting"):
            with span(step, trace_context=trace):
                yield
    finally:
        _hide_text.reset(token)


def llm_callbacks() -> list:
    client = get_client()
    if client is None:
        return []
    return [CallbackHandler(public_key=get_settings().langfuse_public_key)]


def traced_node(name: str, fn):
    """Wraps a graph node. Records only how many items it returned."""
    @wraps(fn)
    def run(state):
        with span(name) as obs:
            result = fn(state)
            if obs is not None:
                obs.update(metadata={f"{k}_count": len(v) for k, v in result.items()
                                     if isinstance(v, list)})
            return result

    return run
