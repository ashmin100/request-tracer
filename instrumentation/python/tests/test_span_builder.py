import asyncio

import pytest
from langchain_core.messages import AIMessage, AIMessageChunk, HumanMessage, ToolMessage
from opentelemetry.trace import StatusCode

from reqtrace import SpanBuilder, current_builder
from tests.conftest import by_name

SECRET = "비밀질문-XYZZY-원문"


def ev(kind, run_id, parent_ids=(), name="-", data=None, metadata=None):
    return {"event": kind, "run_id": run_id, "parent_ids": list(parent_ids), "name": name,
            "data": data or {}, "metadata": metadata or {}}


def llm_events(run_id, parents, model="qwen", text="답", tokens=(100, 20), metadata=None):
    meta = {"ls_model_name": model, "ls_provider": "openai", **(metadata or {})}
    out = AIMessage(content=text, usage_metadata={"input_tokens": tokens[0], "output_tokens": tokens[1],
                                                  "total_tokens": sum(tokens)},
                    response_metadata={"model_name": model, "finish_reason": "stop"})
    return [
        ev("on_chat_model_start", run_id, parents, model, {"input": {"messages": [[HumanMessage(SECRET)]]}}, meta),
        ev("on_chat_model_stream", run_id, parents, model, {"chunk": AIMessageChunk(content=text)}, meta),
        ev("on_chat_model_end", run_id, parents, model, {"output": out}, meta),
    ]


def run(builder, events):
    for e in events:
        builder.observe(e)


def test_main_llm_tool_and_in_tool_llm_make_three_layers(tracer, exporter):
    sb = SpanBuilder(tracer=tracer)
    run(sb, [ev("on_chain_start", "g", [], "LangGraph")])
    run(sb, llm_events("m1", ["g", "model"]))
    run(sb, [ev("on_tool_start", "t1", ["g", "tools"], "summary", {"input": {"file_id": SECRET}})])
    run(sb, llm_events("m2", ["g", "tools", "t1"], tokens=(300, 40)))
    run(sb, [ev("on_tool_end", "t1", ["g", "tools"], "summary", {"output": ToolMessage(SECRET, tool_call_id="c1")})])
    sb.close_all()

    spans = exporter.get_finished_spans()
    root = by_name(spans, "agent.run")[0]
    tool = by_name(spans, "execute_tool summary")[0]
    main_llm, tool_llm = sorted(by_name(spans, "chat qwen"), key=lambda s: s.start_time)

    assert main_llm.parent.span_id == root.context.span_id
    assert tool.parent.span_id == root.context.span_id
    assert tool_llm.parent.span_id == tool.context.span_id
    assert main_llm.attributes["app.agent.layer"] == "main"
    assert tool_llm.attributes["app.agent.layer"] == "in_tool"
    assert main_llm.attributes["gen_ai.usage.input_tokens"] == 100
    assert main_llm.attributes["gen_ai.usage.output_tokens"] == 20
    assert tool_llm.attributes["gen_ai.usage.input_tokens"] == 300
    assert main_llm.attributes["gen_ai.request.model"] == "qwen"
    assert main_llm.attributes["gen_ai.provider.name"] == "openai"
    assert "app.llm.ttft_ms" in main_llm.attributes
    assert [e.name for e in main_llm.events] == ["first_token"]
    assert tool.attributes["gen_ai.tool.name"] == "summary"
    assert tool.attributes["app.tool.output_chars"] == len(SECRET)


@pytest.mark.parametrize("cancel", [asyncio.CancelledError(), GeneratorExit()])
def test_close_all_on_client_cancel_ends_spans_without_error(tracer, exporter, cancel):
    sb = SpanBuilder(tracer=tracer)
    run(sb, [ev("on_tool_start", "t1", ["g"], "load_file_content")])
    run(sb, llm_events("m2", ["g", "t1"])[:2])  # 끝 이벤트 없이 끊김
    sb.begin("stream.hold")
    sb.close_all(cancel)
    sb.close_all(cancel)  # 두 번 불려도 안전

    spans = exporter.get_finished_spans()
    assert {s.name for s in spans} == {"agent.run", "execute_tool load_file_content", "chat qwen", "stream.hold"}
    assert len(spans) == 4
    assert all(s.status.status_code != StatusCode.ERROR for s in spans)
    root = by_name(spans, "agent.run")[0]
    assert root.attributes["app.request.cancelled"] is True
    assert [e.name for e in root.events] == ["request.cancelled"]


def test_cancel_before_run_marks_outermost_open_span(tracer, exporter):
    sb = SpanBuilder(tracer=tracer)
    sb.begin("agent.prepare")
    sb.close_all(asyncio.CancelledError())
    prep = by_name(exporter.get_finished_spans(), "agent.prepare")[0]
    assert prep.status.status_code != StatusCode.ERROR
    assert prep.attributes["app.request.cancelled"] is True
    assert [e.name for e in prep.events] == ["request.cancelled"]


def test_real_exception_still_closes_with_error(tracer, exporter):
    sb = SpanBuilder(tracer=tracer)
    run(sb, [ev("on_tool_start", "t1", [], "x")])
    sb.close_all(TimeoutError("t"))
    spans = exporter.get_finished_spans()
    assert all(s.status.status_code == StatusCode.ERROR for s in spans)
    assert "app.request.cancelled" not in by_name(spans, "agent.run")[0].attributes


def test_request_attributes_also_go_to_outer_span(tracer, exporter):
    with tracer.start_as_current_span("POST /chat"):
        sb = SpanBuilder(tracer=tracer, attributes={"app.request.id": "req-1"})
        sb.begin("agent.prepare")
        sb.close_all(RuntimeError("준비 실패"))
    spans = exporter.get_finished_spans()
    assert by_name(spans, "POST /chat")[0].attributes["app.request.id"] == "req-1"
    assert "agent.run" not in {s.name for s in spans}


def test_concurrent_tools_share_the_same_parent(tracer, exporter):
    sb = SpanBuilder(tracer=tracer)
    run(sb, [
        ev("on_chain_start", "g", [], "LangGraph"),
        ev("on_tool_start", "a", ["g", "tools"], "rag_search"),
        ev("on_tool_start", "b", ["g", "tools"], "web_search"),
        ev("on_tool_end", "b", ["g", "tools"], "web_search", {"output": "x"}),
        ev("on_tool_end", "a", ["g", "tools"], "rag_search", {"output": "y"}),
    ])
    sb.close_all()
    spans = exporter.get_finished_spans()
    a = by_name(spans, "execute_tool rag_search")[0]
    b = by_name(spans, "execute_tool web_search")[0]
    root = by_name(spans, "agent.run")[0]
    assert a.parent.span_id == b.parent.span_id == root.context.span_id


def test_no_message_text_in_attributes_or_events(tracer, exporter, monkeypatch):
    monkeypatch.delenv("TRACE_CONTENT_ENABLED", raising=False)
    sb = SpanBuilder(tracer=tracer)
    run(sb, llm_events("m1", ["g"], text=SECRET))
    run(sb, [
        ev("on_tool_start", "t1", ["g"], "summary", {"input": {"query": SECRET}}),
        ev("on_tool_error", "t1", ["g"], "summary", {"error": ValueError("bad")}),
    ])
    sb.mark("guard.retry", reason="ungrounded_numbers", retry_no=1)
    sb.close_all()
    for s in exporter.get_finished_spans():
        values = [str(v) for v in s.attributes.values()]
        values += [str(v) for e in s.events for v in e.attributes.values()]
        assert not any(SECRET in v for v in values), s.name


def test_prompt_preview_only_when_content_enabled(tracer, exporter, monkeypatch):
    monkeypatch.setenv("TRACE_CONTENT_ENABLED", "true")
    sb = SpanBuilder(tracer=tracer)
    long_q = "가" * 500
    run(sb, [ev("on_chat_model_start", "m1", [], "qwen", {"input": {"messages": [[HumanMessage(long_q)]]}},
                {"ls_model_name": "qwen"})])
    sb.close_all()
    llm = by_name(exporter.get_finished_spans(), "chat qwen")[0]
    assert llm.attributes["app.prompt.preview"] == "가" * 200


def test_tool_error_sets_error_status_with_truncated_message(tracer, exporter):
    sb = SpanBuilder(tracer=tracer)
    run(sb, [
        ev("on_tool_start", "t1", [], "pandas_ai"),
        ev("on_tool_error", "t1", [], "pandas_ai", {"error": RuntimeError("e" * 2000)}),
    ])
    sb.close_all()
    tool = by_name(exporter.get_finished_spans(), "execute_tool pandas_ai")[0]
    assert tool.status.status_code == StatusCode.ERROR
    assert len(tool.status.description) <= 520
    assert tool.attributes["app.tool.status"] == "error"
    assert [e.name for e in tool.events] == ["exception"]


def test_error_tool_message_marks_tool_status(tracer, exporter):
    sb = SpanBuilder(tracer=tracer)
    run(sb, [
        ev("on_tool_start", "t1", [], "pandas_ai"),
        ev("on_tool_end", "t1", [], "pandas_ai", {"output": ToolMessage("x", tool_call_id="c", status="error")}),
    ])
    sb.close_all()
    tool = by_name(exporter.get_finished_spans(), "execute_tool pandas_ai")[0]
    assert tool.attributes["app.tool.status"] == "error"


def test_subagent_chain_becomes_span_and_parents_its_llm(tracer, exporter):
    sb = SpanBuilder(tracer=tracer)
    meta = {"lc_agent_name": "researcher"}
    run(sb, [
        ev("on_tool_start", "task1", ["g"], "task"),
        ev("on_chain_start", "s1", ["g", "task1"], "researcher", metadata=meta),
        ev("on_chain_start", "s1-model", ["g", "task1", "s1"], "model", metadata=meta),
    ])
    run(sb, llm_events("m3", ["g", "task1", "s1", "s1-model"], metadata=meta))
    run(sb, [ev("on_chain_end", "s1", ["g", "task1"], "researcher", metadata=meta),
             ev("on_tool_end", "task1", ["g"], "task", {"output": "done"})])
    sb.close_all()
    spans = exporter.get_finished_spans()
    sub = by_name(spans, "subagent researcher")[0]
    tool = by_name(spans, "execute_tool task")[0]
    llm = by_name(spans, "chat qwen")[0]
    assert sub.parent.span_id == tool.context.span_id
    assert llm.parent.span_id == sub.context.span_id
    assert llm.attributes["app.agent.name"] == "researcher"


def test_mark_adds_event_to_root_and_bad_events_never_raise(tracer, exporter):
    sb = SpanBuilder(tracer=tracer)
    sb.observe({"event": "on_tool_end"})  # run_id 없음
    sb.observe({})
    sb.mark("guard.retry", reason="web_force", retry_no=2)
    sb.close_all()
    root = by_name(exporter.get_finished_spans(), "agent.run")[0]
    assert [(e.name, dict(e.attributes)) for e in root.events] == [
        ("guard.retry", {"reason": "web_force", "retry_no": 2})]


def test_prepare_phase_is_sibling_of_run(tracer, exporter):
    with tracer.start_as_current_span("HTTP POST"):
        sb = SpanBuilder(tracer=tracer)
        sb.begin("agent.prepare")
        sb.end("agent.prepare")
        run(sb, [ev("on_tool_start", "t1", [], "x")])
        sb.close_all()
    spans = exporter.get_finished_spans()
    http = by_name(spans, "HTTP POST")[0]
    assert by_name(spans, "agent.prepare")[0].parent.span_id == http.context.span_id
    assert by_name(spans, "agent.run")[0].parent.span_id == http.context.span_id


def test_current_builder_is_registered_and_cleared(tracer):
    sb = SpanBuilder(tracer=tracer)
    assert current_builder() is sb
    sb.close_all()
    assert current_builder() is None


def test_parent_falls_back_to_run_even_if_another_span_is_current(tracer, exporter):
    sb = SpanBuilder(tracer=tracer)
    run(sb, [ev("on_chain_start", "g", [], "LangGraph")])
    with tracer.start_as_current_span("POST"):  # 그 순간 열려 있던 httpx span
        run(sb, [ev("on_tool_start", "t1", ["g", "tools"], "summary")])
        run(sb, llm_events("m2", ["g", "model"]))
    run(sb, [ev("on_tool_end", "t1", ["g", "tools"], "summary", {"output": "x"})])
    sb.close_all()
    spans = exporter.get_finished_spans()
    root = by_name(spans, "agent.run")[0]
    assert by_name(spans, "execute_tool summary")[0].parent.span_id == root.context.span_id
    assert by_name(spans, "chat qwen")[0].parent.span_id == root.context.span_id


def test_provider_override_replaces_reported_provider(tracer, exporter):
    sb = SpanBuilder(tracer=tracer, provider_override="vllm")
    run(sb, llm_events("m1", []))
    sb.close_all()
    assert by_name(exporter.get_finished_spans(), "chat qwen")[0].attributes["gen_ai.provider.name"] == "vllm"


def test_provider_kept_without_override(tracer, exporter):
    sb = SpanBuilder(tracer=tracer)
    run(sb, llm_events("m1", []))
    sb.close_all()
    assert by_name(exporter.get_finished_spans(), "chat qwen")[0].attributes["gen_ai.provider.name"] == "openai"


def test_llm_without_first_token_closed_by_error_is_marked(tracer, exporter):
    sb = SpanBuilder(tracer=tracer)
    run(sb, llm_events("m1", [])[:1])  # 시작만, 조각 없음
    sb.close_all(TimeoutError("no chunk from model within 130s"))
    llm = by_name(exporter.get_finished_spans(), "chat qwen")[0]
    assert llm.status.status_code == StatusCode.ERROR
    assert [e.name for e in llm.events] == ["exception"]
    assert llm.events[0].attributes["exception.type"] == "TimeoutError"
    assert llm.attributes["app.llm.first_token_received"] is False


def test_llm_with_first_token_is_marked_received(tracer, exporter):
    sb = SpanBuilder(tracer=tracer)
    run(sb, llm_events("m1", []))
    sb.close_all()
    assert by_name(exporter.get_finished_spans(), "chat qwen")[0].attributes["app.llm.first_token_received"] is True


def test_start_builder_disabled_is_noop(tracer, exporter, monkeypatch):
    from reqtrace import start_builder
    monkeypatch.delenv("OTEL_TRACING_ENABLED", raising=False)
    sb = start_builder(tracer=tracer)
    assert current_builder() is None
    run(sb, llm_events("m1", []))
    sb.begin("agent.prepare")
    sb.end("agent.prepare")
    sb.mark("guard.retry", reason="x", retry_no=1)
    sb.close_all(RuntimeError("x"))
    assert exporter.get_finished_spans() == ()


def test_start_builder_enabled_returns_real_builder(tracer, exporter, monkeypatch):
    from reqtrace import start_builder
    monkeypatch.setenv("OTEL_TRACING_ENABLED", "true")
    sb = start_builder(tracer=tracer, provider_override="vllm")
    assert current_builder() is sb
    run(sb, llm_events("m1", []))
    sb.close_all()
    assert by_name(exporter.get_finished_spans(), "chat qwen")[0].attributes["gen_ai.provider.name"] == "vllm"
