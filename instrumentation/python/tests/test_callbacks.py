"""astream_events 를 쓰지 않는 경로: LangChain 콜백 → 같은 SpanBuilder 규칙, 경로 데코레이터, 단계 헬퍼."""
import inspect

import pytest
from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import AIMessage
from langchain_core.outputs import ChatGeneration, ChatResult
from langchain_core.tools import tool
from opentelemetry.trace import SpanKind, StatusCode

from reqtrace import SpanBuilder, callback_handlers, current_builder, stage, trace_route, traced
from tests.conftest import by_name


class Fake(BaseChatModel):
    fail: bool = False

    @property
    def _llm_type(self):
        return "fake"

    @property
    def _identifying_params(self):
        return {"model_name": "fake-model"}

    def _generate(self, messages, stop=None, run_manager=None, **kw):
        if self.fail:
            raise TimeoutError("모델 응답 없음")
        msg = AIMessage("답", usage_metadata={"input_tokens": 11, "output_tokens": 3, "total_tokens": 14})
        return ChatResult(generations=[ChatGeneration(message=msg)])


@pytest.fixture
def helper_tracer(tracer, monkeypatch):
    monkeypatch.setattr("reqtrace.spans.get_tracer", lambda: tracer)
    monkeypatch.setattr("reqtrace.span_builder.get_tracer", lambda: tracer)
    monkeypatch.setenv("OTEL_TRACING_ENABLED", "true")
    return tracer


async def test_callbacks_build_tool_and_in_tool_llm_spans(helper_tracer, exporter):
    @tool
    async def summary(x: str) -> str:
        """요약"""
        return (await Fake().ainvoke("q")).content

    sb = SpanBuilder(tracer=helper_tracer, callback_mode=True)
    await summary.ainvoke({"x": "a"}, config={"callbacks": callback_handlers()})
    sb.close_all()
    spans = exporter.get_finished_spans()
    root = by_name(spans, "agent.run")[0]
    t = by_name(spans, "execute_tool summary")[0]
    llm = [s for s in spans if s.name.startswith("chat ")][0]
    assert t.parent.span_id == root.context.span_id
    assert llm.parent.span_id == t.context.span_id
    assert llm.attributes["app.agent.layer"] == "in_tool"
    assert llm.attributes["gen_ai.usage.input_tokens"] == 11
    assert llm.attributes["gen_ai.usage.output_tokens"] == 3


async def test_llm_error_via_callback_closes_span_with_error(helper_tracer, exporter):
    sb = SpanBuilder(tracer=helper_tracer, callback_mode=True)
    with pytest.raises(TimeoutError):
        await Fake(fail=True).ainvoke("q", config={"callbacks": callback_handlers()})
    sb.close_all()
    llm = [s for s in exporter.get_finished_spans() if s.name.startswith("chat ")][0]
    assert llm.status.status_code == StatusCode.ERROR
    assert llm.attributes["app.llm.first_token_received"] is False


def test_callback_handlers_only_for_callback_mode_builder(tracer):
    assert callback_handlers() == []
    sb = SpanBuilder(tracer=tracer)  # astream_events 경로(이벤트 방식)
    assert callback_handlers() == []
    sb.close_all()
    sb = SpanBuilder(tracer=tracer, callback_mode=True)
    handlers = callback_handlers()
    assert len(handlers) == 1 and callback_handlers()[0] is handlers[0]
    sb.close_all()


async def test_same_llm_seen_by_two_handlers_makes_one_span(helper_tracer, exporter):
    sb = SpanBuilder(tracer=helper_tracer, callback_mode=True)
    h = callback_handlers()
    await Fake(callbacks=h).ainvoke("q", config={"callbacks": h})
    sb.close_all()
    assert len([s for s in exporter.get_finished_spans() if s.name.startswith("chat ")]) == 1


async def test_trace_route_plain_result(helper_tracer, exporter):
    @trace_route("chat.title", attributes=lambda args, kwargs: {"app.request.id": f"r{args[0]}"},
                 builder_kwargs=lambda args, kwargs: {"provider_override": "vllm"})
    async def route(a: int, b: str = "x") -> dict:
        assert current_builder() is not None
        await Fake().ainvoke("q", config={"callbacks": callback_handlers()})
        return {"ok": a}

    assert list(inspect.signature(route).parameters) == ["a", "b"]
    assert route.__reqtrace_root__ == "chat.title"
    assert await route(1) == {"ok": 1}
    assert current_builder() is None
    spans = exporter.get_finished_spans()
    root = by_name(spans, "chat.title")[0]
    assert root.attributes["app.request.id"] == "r1"
    assert [s for s in spans if s.name.startswith("chat ")][0].attributes["gen_ai.provider.name"] == "vllm"
    assert [s for s in spans if s.name.startswith("chat ")][0].parent.span_id == root.context.span_id


async def test_trace_route_error_marks_root(helper_tracer, exporter):
    @trace_route("chat.memory")
    async def route():
        await Fake().ainvoke("q", config={"callbacks": callback_handlers()})
        raise ValueError("실패")

    with pytest.raises(ValueError):
        await route()
    assert by_name(exporter.get_finished_spans(), "chat.memory")[0].status.status_code == StatusCode.ERROR


async def test_trace_route_streaming_closes_after_body(helper_tracer, exporter):
    from starlette.responses import StreamingResponse

    async def body():
        yield "a"
        await Fake().ainvoke("q", config={"callbacks": callback_handlers()})
        yield "b"

    @trace_route("docsbot.chat")
    async def route():
        return StreamingResponse(body())

    resp = await route()
    assert "docsbot.chat" not in {s.name for s in exporter.get_finished_spans()}
    assert [c async for c in resp.body_iterator] == ["a", "b"]
    spans = exporter.get_finished_spans()
    root = by_name(spans, "docsbot.chat")[0]
    assert [s for s in spans if s.name.startswith("chat ")][0].parent.span_id == root.context.span_id


async def test_trace_route_noop_when_disabled(tracer, exporter, monkeypatch):
    monkeypatch.delenv("OTEL_TRACING_ENABLED", raising=False)

    @trace_route("chat.title")
    async def route():
        assert current_builder() is None
        return 1

    assert await route() == 1


async def test_stage_records_result_attributes(helper_tracer, exporter):
    async def chunking():
        return ["full", [1, 2], [1, 2, 3]]

    result = await stage("chunk", chunking(), result_attributes=lambda r: {"app.chunk.count": len(r[2])})
    assert result[2] == [1, 2, 3]
    assert by_name(exporter.get_finished_spans(), "chunk")[0].attributes["app.chunk.count"] == 3


async def test_traced_with_argument_and_result_attributes(helper_tracer, exporter):
    @traced("es.search", lambda args, kwargs: {"app.es.top_k": kwargs.get("top_k", 15)}, SpanKind.CLIENT,
            result_attributes=lambda r: {"app.es.results": len(r)})
    async def search(config, query, top_k=15):
        return [1, 2]

    await search({}, "q", top_k=7)
    s = by_name(exporter.get_finished_spans(), "es.search")[0]
    assert s.attributes["app.es.top_k"] == 7
    assert s.attributes["app.es.results"] == 2
