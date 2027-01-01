"""Spans are collected in memory: nothing is sent to Langfuse."""
import json
from types import SimpleNamespace
from typing import TypedDict

import pytest
from langchain_core.language_models.fake_chat_models import GenericFakeChatModel
from langchain_core.messages import AIMessage
from langgraph.graph import END, START, StateGraph
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter

from app.core import tracing

SECRET_EMAIL = "meera@example.com"


class State(TypedDict, total=False):
    items: list


def make_client(monkeypatch, key, capture_text=True):
    exporter = InMemorySpanExporter()
    client = tracing.build_client(key, "sk-test", "http://localhost:9", capture_text,
                                  span_exporter=exporter, tracer_provider=TracerProvider())
    monkeypatch.setattr(tracing, "get_client", lambda: client)
    monkeypatch.setattr(tracing, "get_settings",
                        lambda: SimpleNamespace(langfuse_public_key=key))
    return client, exporter


def run_graph(thread_id, hide_text=False):
    def node(state):
        reply = AIMessage(content="ok", usage_metadata={
            "input_tokens": 7, "output_tokens": 3, "total_tokens": 10})
        llm = GenericFakeChatModel(messages=iter([reply]))
        llm.invoke(f"mail {SECRET_EMAIL}", config={"callbacks": tracing.llm_callbacks()})
        return {"items": [1, 2]}

    g = StateGraph(State)
    g.add_node("extract", tracing.traced_node("extract", node))
    g.add_edge(START, "extract")
    g.add_edge("extract", END)
    with tracing.meeting_trace(thread_id, "start", hide_text):
        g.compile().invoke({})


def dump(spans):
    return json.dumps([dict(s.attributes) for s in spans], default=str)


def test_one_trace_per_meeting_with_nested_spans_and_tokens(monkeypatch):
    client, exporter = make_client(monkeypatch, "pk-one")
    run_graph("meeting-1")
    run_graph("meeting-1")  # a later step of the same meeting
    client.flush()
    spans = exporter.get_finished_spans()
    assert len({s.context.trace_id for s in spans}) == 1
    by_id = {s.context.span_id: s.name for s in spans}
    node = next(s for s in spans if s.name == "extract")
    llm = next(s for s in spans if s.name == "GenericFakeChatModel")
    assert by_id[node.parent.span_id] == "start"
    assert by_id[llm.parent.span_id] == "extract"
    assert "10" in dump([llm])
    assert SECRET_EMAIL not in dump(spans) and "[EMAIL_1]" in dump(spans)


def test_text_can_be_hidden(monkeypatch):
    client, exporter = make_client(monkeypatch, "pk-two", capture_text=False)
    run_graph("meeting-2")
    client.flush()
    text = dump(exporter.get_finished_spans())
    assert "mail " not in text and "[hidden]" in text


def test_guest_text_is_never_sent(monkeypatch):
    client, exporter = make_client(monkeypatch, "pk-guest")
    run_graph("guest-1", hide_text=True)
    client.flush()
    text = dump(exporter.get_finished_spans())
    assert "mail " not in text and "[hidden]" in text


def test_errors_keep_the_type_but_not_the_message(monkeypatch):
    client, exporter = make_client(monkeypatch, "pk-three")
    with pytest.raises(ValueError):
        with tracing.span("boom"):
            raise ValueError("token abc123")
    client.flush()
    spans = exporter.get_finished_spans()
    everything = dump(spans) + str([(e.name, dict(e.attributes)) for s in spans for e in s.events])
    assert "ValueError" in everything and "abc123" not in everything


def test_nothing_happens_without_keys():
    assert tracing.llm_callbacks() == []
    with tracing.meeting_trace("x", "start"):
        with tracing.span("y") as obs:
            assert obs is None
