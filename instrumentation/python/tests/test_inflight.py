"""진행 중 구간 표시(span.started): 진짜 span 이 끝나기 전에 시작 사실을 먼저 내보낸다."""
import pytest

from reqtrace import SpanBuilder, es_write
from tests.conftest import by_name
from tests.test_span_builder import SECRET, ev, llm_events, run


@pytest.fixture(autouse=True)
def _markers_on(monkeypatch):
    monkeypatch.setenv("TRACE_INFLIGHT_MARKERS", "true")


def _markers(exporter):
    return [s for s in exporter.get_finished_spans() if s.name == "span.started"]


def test_marker_for_open_llm_span_is_exported_before_it_ends(tracer, exporter, monkeypatch):
    monkeypatch.delenv("TRACE_INFLIGHT_MARKERS", raising=False)  # 기본값은 켜짐
    sb = SpanBuilder(tracer=tracer)
    run(sb, llm_events("m1", [])[:1])  # 시작만, 아직 진행 중
    markers = {m.attributes["app.inflight.name"]: m for m in _markers(exporter)}
    assert set(markers) == {"agent.run", "chat qwen"}
    assert markers["chat qwen"].attributes["app.inflight.kind"] == "llm"
    assert markers["agent.run"].attributes["app.inflight.kind"] == "agent"
    assert "chat qwen" not in {s.name for s in exporter.get_finished_spans()}

    sb.close_all()
    llm = by_name(exporter.get_finished_spans(), "chat qwen")[0]
    marker = markers["chat qwen"]
    assert marker.attributes["app.inflight.span_id"] == format(llm.context.span_id, "016x")
    assert marker.parent.span_id == llm.parent.span_id
    assert marker.context.trace_id == llm.context.trace_id
    assert marker.attributes["app.inflight.start_us"] == llm.start_time // 1000


def test_markers_for_tool_subagent_phase_and_helpers(tracer, exporter, monkeypatch):
    monkeypatch.setattr("reqtrace.spans.get_tracer", lambda: tracer)
    sb = SpanBuilder(tracer=tracer)
    sb.begin("agent.prepare")
    sb.end("agent.prepare")
    run(sb, [ev("on_tool_start", "t1", [], "task"),
             ev("on_chain_start", "s1", ["t1"], "researcher", metadata={"lc_agent_name": "researcher"})])
    sb.begin("stream.hold")
    with es_write("usage"):
        pass
    sb.close_all()
    kinds = {m.attributes["app.inflight.name"]: m.attributes["app.inflight.kind"] for m in _markers(exporter)}
    assert kinds == {"agent.prepare": "agent", "agent.run": "agent", "execute_tool task": "tool",
                     "subagent researcher": "subagent", "stream.hold": "hold", "es.write": "es"}


def test_markers_off_by_env(tracer, exporter, monkeypatch):
    monkeypatch.setenv("TRACE_INFLIGHT_MARKERS", "false")
    sb = SpanBuilder(tracer=tracer)
    run(sb, llm_events("m1", []))
    sb.close_all()
    assert _markers(exporter) == []


def test_marker_has_no_message_text(tracer, exporter):
    sb = SpanBuilder(tracer=tracer)
    run(sb, llm_events("m1", [], text=SECRET))
    run(sb, [ev("on_tool_start", "t1", [], "summary", {"input": {"q": SECRET}})])
    sb.close_all()
    for m in _markers(exporter):
        assert not any(SECRET in str(v) for v in m.attributes.values())
        assert set(m.attributes) == {"app.inflight.span_id", "app.inflight.name", "app.inflight.kind",
                                     "app.inflight.start_us"}


@pytest.mark.parametrize("name, kind", [("parse pdf", "parse"), ("image.extract", "image"),
                                        ("file.download", "http"), ("file.fetch_text", "http"),
                                        ("content.precheck", "precheck"), ("chunk", "chunk"), ("embed", "embed"),
                                        ("rerank", "rerank"), ("memory.edit", "http"), ("es.search", "es"),
                                        ("docsbot.chat", "agent"), ("learn.upload", "agent"),
                                        ("deep_research.run", "agent")])
def test_helper_marker_kinds(tracer, exporter, monkeypatch, name, kind):
    from reqtrace import span
    monkeypatch.setattr("reqtrace.spans.get_tracer", lambda: tracer)
    with span(name):
        assert _markers(exporter)[0].attributes["app.inflight.kind"] == kind
