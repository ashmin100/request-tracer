"""토큰(요청 한 건 전용): 구간별 하위 합계, 요청의 층·도구별 합, 첫 메인 호출 입력과 그 평소 값, 목록 토큰 순 정렬."""

from fastapi.testclient import TestClient

from main import create_app
from tests.factory import llm, sp, tr, us
from tests.test_api import FakeStore
from tracer.tokens import subtree_tokens, trace_tokens

A, B, C = "a1" * 16, "b2" * 16, "c3" * 16


def trace_a():
    # 메인 LLM 2번, 도구 안 LLM 1번, 서브 에이전트 안 LLM 1번
    return tr(
        sp("POST /chat", 0, 30, id="r", kind="server", attrs={"http.request.method": "POST", "http.route": "/chat"}),
        sp("agent.run", 0.1, 30, id="run", parent="r"),
        llm(1, 3, parent="run", inp=8000, out=100, id="m1", attrs={"gen_ai.usage.cache_read_input_tokens": 6000}),
        sp("execute_tool read_file", 3, 10, id="tool", parent="run", attrs={"gen_ai.tool.name": "read_file"}),
        llm(4, 9, parent="tool", layer="in_tool", inp=9000, out=600, id="t1"),
        sp("subagent research", 10, 20, id="sub", parent="run"),
        llm(11, 19, parent="sub", model="gpt-x", inp=2000, out=500, id="s1",
            attrs={"gen_ai.usage.reasoning_output_tokens": 300}),
        llm(21, 29, parent="run", inp=12000, out=900, id="m2"),
        trace_id=A,
    )


def trace_b():
    return tr(
        sp("POST /chat", 100, 110, id="r", kind="server"),
        llm(101, 105, parent="r", inp=7500, out=50, id="m1"),
        sp("execute_tool table", 105, 109, id="tool", parent="r"),
        llm(106, 108, parent="tool", layer="in_tool", inp=1000, out=10, id="t1",
            attrs={"app.llm.parent_tool": "analyze_table"}),
        trace_id=B,
    )


def no_llm():
    return tr(sp("GET /health", 200, 200.1, id="h", kind="server"), trace_id=C)


def test_subtree_tokens_sum_self_and_descendants():
    tot = subtree_tokens(trace_a())
    assert tot["r"] == (31000, 2100)
    assert tot["tool"] == (9000, 600) and tot["sub"] == (2000, 500) and tot["m1"] == (8000, 100)
    assert "h" not in subtree_tokens(no_llm())  # LLM 이 없으면 값 없음


def test_trace_tokens_layers_tools_and_first_call():
    t = trace_tokens(trace_a())
    assert (t.input, t.output, t.cache_read, t.reasoning, t.llm_calls) == (31000, 2100, 6000, 300, 4)
    assert {x.layer: (x.llm_calls, x.input, x.output) for x in t.by_layer} == {
        "main": (2, 20000, 1000), "in_tool": (1, 9000, 600), "subagent": (1, 2000, 500)}
    assert [(x.tool, x.llm_calls, x.input) for x in t.by_tool] == [("read_file", 1, 9000)]
    assert t.first_call_input == 8000
    assert [x.tool for x in trace_tokens(trace_b()).by_tool] == ["analyze_table"]  # app.llm.parent_tool 우선
    empty = trace_tokens(no_llm())
    assert (empty.llm_calls, empty.first_call_input, empty.by_layer) == (0, None, [])


def test_synthesized_open_span_is_not_a_call():
    t = trace_b()
    t.spans.append(sp("chat qwen", 109, 110, id="open", parent="r").model_copy(update={"incomplete": True}))
    assert trace_tokens(t).llm_calls == 2


def app_at(traces, now_s):
    app = create_app(store=FakeStore(traces), web_dir=None)
    app.state.analyzer.clock = lambda: us(now_s) / 1e6
    return app


def test_detail_tokens_with_usual_first_call_input():
    with TestClient(app_at([trace_b(), trace_a(), no_llm()], now_s=300)) as c:
        d = c.get(f"/api/traces/{A}").json()
        tk = d["tokens"]
        assert (tk["input"], tk["llm_calls"], tk["first_call_input"]) == (31000, 4, 8000)
        assert tk["usual_first_call_input"] == {"median": 7750.0, "min": 7500, "samples": 2}
        root = next(s for s in d["spans"] if s["span_id"] == "r")
        assert (root["tokens_in_total"], root["tokens_out_total"]) == (31000, 2100)
        assert next(s for s in c.get(f"/api/traces/{C}").json()["spans"])["tokens_in_total"] is None
        # 평소 기준을 바꾸면(기간 1시간: 300초 시점에서 0-200초 요청 모두 포함) 같은 값, 잘못된 값은 422
        assert c.get(f"/api/traces/{A}", params={"baseline_window": 1, "baseline_max_traces": 1000}
                     ).json()["tokens"]["usual_first_call_input"]["samples"] == 2
        assert c.get(f"/api/traces/{A}", params={"baseline_max_traces": 7}).status_code == 422


def test_tokens_endpoint_removed():
    with TestClient(app_at([trace_a()], now_s=300)) as c:
        assert c.get("/api/tokens").status_code == 404


def test_api_sort_tokens():
    with TestClient(create_app(store=FakeStore([trace_b(), trace_a(), no_llm()]), web_dir=None)) as c:
        ids = [r["trace_id"] for r in c.get("/api/traces", params={"sort": "tokens"}).json()]
        assert ids == [A, B, C]
        assert c.get("/api/traces", params={"sort": "cost"}).status_code == 422


def test_sort_tokens_picks_largest_in_window_not_latest():
    with TestClient(create_app(store=FakeStore([trace_b(), trace_a(), no_llm()]), web_dir=None)) as c:
        ids = [r["trace_id"] for r in c.get("/api/traces", params={"sort": "tokens", "limit": 1}).json()]
        assert ids == [A]
