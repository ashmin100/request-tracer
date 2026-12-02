from langchain_core.tools import tool
from opentelemetry.trace import SpanKind, StatusCode

import pytest

from reqtrace import SpanBuilder, aspan, es_write, file_download, guard_retry, parse, span, stream_first_chunk, \
    tool_error_swallowed, traced
from tests.conftest import by_name


def test_span_without_builder_uses_current_context(tracer, exporter, monkeypatch):
    monkeypatch.setattr("reqtrace.spans.get_tracer", lambda: tracer)
    with tracer.start_as_current_span("outer"):
        with es_write("usage", docs=3):
            pass
    spans = exporter.get_finished_spans()
    es = by_name(spans, "es.write")[0]
    assert es.parent.span_id == by_name(spans, "outer")[0].context.span_id
    assert es.kind == SpanKind.CLIENT
    assert es.attributes["app.es.target"] == "usage"
    assert es.attributes["app.es.docs"] == 3


def test_span_inside_builder_hangs_under_run(tracer, exporter, monkeypatch):
    monkeypatch.setattr("reqtrace.spans.get_tracer", lambda: tracer)
    sb = SpanBuilder(tracer=tracer)
    with parse("pptx", size=2048) as s:
        s.set_attribute("app.file.chars", 10)
    sb.close_all()
    spans = exporter.get_finished_spans()
    p = by_name(spans, "parse pptx")[0]
    assert p.parent.span_id == by_name(spans, "agent.run")[0].context.span_id
    assert p.attributes["app.file.ext"] == "pptx"
    assert p.attributes["app.file.bytes"] == 2048


def test_span_records_error_and_reraises(tracer, exporter, monkeypatch):
    monkeypatch.setattr("reqtrace.spans.get_tracer", lambda: tracer)
    with pytest.raises(ValueError):
        with file_download():
            raise ValueError("x" * 900)
    s = by_name(exporter.get_finished_spans(), "file.download")[0]
    assert s.status.status_code == StatusCode.ERROR
    assert len(s.status.description) <= 520


async def test_span_inside_langchain_tool_hangs_under_tool_span(tracer, exporter, monkeypatch):
    monkeypatch.setattr("reqtrace.spans.get_tracer", lambda: tracer)

    @tool
    async def save(x: str) -> str:
        """저장"""
        async with aspan("es.write", {"app.es.target": "usage"}):
            pass
        return "ok"

    sb = SpanBuilder(tracer=tracer)
    async for e in save.astream_events({"x": "a"}, version="v2"):
        sb.observe(e)
    sb.close_all()
    spans = exporter.get_finished_spans()
    assert by_name(spans, "es.write")[0].parent.span_id == by_name(spans, "execute_tool save")[0].context.span_id


async def test_traced_decorator_wraps_async_function(tracer, exporter, monkeypatch):
    monkeypatch.setattr("reqtrace.spans.get_tracer", lambda: tracer)

    @traced("file.download", kind=SpanKind.CLIENT)
    async def dl(a, b=1):
        return a + b

    assert await dl(1, b=2) == 3
    assert by_name(exporter.get_finished_spans(), "file.download")[0].kind == SpanKind.CLIENT


def test_event_helpers_attach_to_run(tracer, exporter):
    sb = SpanBuilder(tracer=tracer)
    guard_retry("ungrounded_numbers", 1)
    tool_error_swallowed("pandas_ai", "RuntimeError")
    stream_first_chunk()
    sb.close_all()
    root = by_name(exporter.get_finished_spans(), "agent.run")[0]
    assert [e.name for e in root.events] == ["guard.retry", "tool.error_swallowed", "stream.first_chunk_to_user"]
    assert dict(root.events[0].attributes) == {"reason": "ungrounded_numbers", "retry_no": 1}
    assert root.events[1].attributes["gen_ai.tool.name"] == "pandas_ai"


def test_event_helpers_without_builder_are_noop():
    guard_retry("x", 1)
    tool_error_swallowed("t", "E")
    stream_first_chunk()


def test_span_hold_helper(tracer, exporter, monkeypatch):
    monkeypatch.setattr("reqtrace.spans.get_tracer", lambda: tracer)
    from reqtrace import stream_hold
    with stream_hold():
        pass
    assert by_name(exporter.get_finished_spans(), "stream.hold")
    with span("x", {"a": 1}):
        pass


def test_span_inside_builder_ignores_unrelated_current_span(tracer, exporter, monkeypatch):
    monkeypatch.setattr("reqtrace.spans.get_tracer", lambda: tracer)
    sb = SpanBuilder(tracer=tracer)
    with tracer.start_as_current_span("POST"):
        with es_write("usage"):
            pass
    sb.close_all()
    spans = exporter.get_finished_spans()
    assert by_name(spans, "es.write")[0].parent.span_id == by_name(spans, "agent.run")[0].context.span_id


async def test_aspan_without_builder_never_waits_inside_tool(monkeypatch):
    waits = []

    async def fake_sleep(s):
        waits.append(s)

    monkeypatch.setattr("reqtrace.spans.asyncio.sleep", fake_sleep)

    @tool
    async def save(x: str) -> str:
        """저장"""
        async with aspan("es.write"):
            pass
        return "ok"

    async for _ in save.astream_events({"x": "a"}, version="v2"):
        pass
    assert waits == []
