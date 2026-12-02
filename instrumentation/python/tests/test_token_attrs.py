"""토큰 분석용 chat span 속성: 캐시·추론 토큰, 도구 안 호출의 도구 이름, 메시지 개수."""
from langchain_core.messages import AIMessage, HumanMessage, SystemMessage

from reqtrace import SpanBuilder
from tests.conftest import by_name
from tests.test_span_builder import ev, run


def _llm(run_id, parents, usage, messages=None, meta=None):
    meta = {"ls_model_name": "qwen", **(meta or {})}
    msgs = messages or [SystemMessage("규칙"), HumanMessage("질문")]
    return [
        ev("on_chat_model_start", run_id, parents, "qwen", {"input": {"messages": [msgs]}}, meta),
        ev("on_chat_model_end", run_id, parents, "qwen", {"output": AIMessage("답", usage_metadata=usage)}, meta),
    ]


BASE = {"input_tokens": 100, "output_tokens": 20, "total_tokens": 120}


def test_cache_and_reasoning_tokens_recorded(tracer, exporter):
    usage = {**BASE, "input_token_details": {"cache_read": 60, "cache_creation": 10},
             "output_token_details": {"reasoning": 7}}
    sb = SpanBuilder(tracer=tracer)
    run(sb, _llm("m1", [], usage))
    sb.close_all()
    a = by_name(exporter.get_finished_spans(), "chat qwen")[0].attributes
    assert a["gen_ai.usage.cache_read_input_tokens"] == 60
    assert a["gen_ai.usage.cache_creation_input_tokens"] == 10
    assert a["gen_ai.usage.reasoning_output_tokens"] == 7


def test_missing_details_create_no_attributes(tracer, exporter):
    sb = SpanBuilder(tracer=tracer)
    run(sb, _llm("m1", [], BASE))
    sb.close_all()
    a = by_name(exporter.get_finished_spans(), "chat qwen")[0].attributes
    for key in ("gen_ai.usage.cache_read_input_tokens", "gen_ai.usage.cache_creation_input_tokens",
                "gen_ai.usage.reasoning_output_tokens"):
        assert key not in a


def test_in_tool_llm_records_parent_tool_and_main_does_not(tracer, exporter):
    sb = SpanBuilder(tracer=tracer)
    run(sb, _llm("m1", ["g"], BASE))
    run(sb, [ev("on_tool_start", "t1", ["g"], "summary")])
    run(sb, [ev("on_chain_start", "c1", ["g", "t1"], "RunnableSequence")])
    run(sb, _llm("m2", ["g", "t1", "c1"], BASE))
    sb.close_all()
    main, inner = sorted(by_name(exporter.get_finished_spans(), "chat qwen"), key=lambda s: s.start_time)
    assert "app.llm.parent_tool" not in main.attributes
    assert inner.attributes["app.llm.parent_tool"] == "summary"
    assert inner.attributes["app.agent.layer"] == "in_tool"


def test_subagent_llm_has_agent_name_and_nearest_tool(tracer, exporter):
    meta = {"lc_agent_name": "skill-executor"}
    sb = SpanBuilder(tracer=tracer)
    run(sb, [ev("on_tool_start", "task1", ["g"], "task"),
             ev("on_chain_start", "s1", ["g", "task1"], "skill-executor", metadata=meta)])
    run(sb, _llm("m3", ["g", "task1", "s1", "model"], BASE, meta=meta))
    sb.close_all()
    a = by_name(exporter.get_finished_spans(), "chat qwen")[0].attributes
    assert a["app.agent.name"] == "skill-executor"
    assert a["app.llm.parent_tool"] == "task"


def test_request_message_count_and_chars(tracer, exporter):
    msgs = [SystemMessage("가" * 10), HumanMessage("나" * 5), AIMessage("다" * 3)]
    sb = SpanBuilder(tracer=tracer)
    run(sb, _llm("m1", [], BASE, messages=msgs))
    sb.close_all()
    a = by_name(exporter.get_finished_spans(), "chat qwen")[0].attributes
    assert a["app.request.messages"] == 3
    assert a["app.request.chars"] == 18
