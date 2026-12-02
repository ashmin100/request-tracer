"""토큰 분석: 요청 한 건의 하위 합계, 기간 집계(모델·층·도구·경로별, 상위 목록, 추이, 이전 기간), 비용."""

import time

from fastapi.testclient import TestClient

from main import create_app
from tests.factory import llm, sp, tr, us
from tests.test_api import FakeStore
from tracer.tokens import Pricing, load_pricing, subtree_tokens, token_report

A, B, C = "a1" * 16, "b2" * 16, "c3" * 16
INTERNAL = {"vllm"}
PRICE = Pricing(currency="USD", models={"gpt-x": {"input_per_mtok": 2.0, "output_per_mtok": 8.0}})


def trace_a():
    # 메인 LLM 2번(사내), 도구 안 LLM 1번(사내), 서브 에이전트 안 LLM 1번(외부)
    return tr(
        sp("POST /chat", 0, 30, id="r", kind="server", attrs={"http.request.method": "POST", "http.route": "/chat"}),
        sp("agent.run", 0.1, 30, id="run", parent="r"),
        llm(1, 3, parent="run", inp=8000, out=100, id="m1", attrs={"gen_ai.provider.name": "vllm",
                                                                   "gen_ai.usage.cache_read_input_tokens": 6000}),
        sp("execute_tool read_file", 3, 10, id="tool", parent="run", attrs={"gen_ai.tool.name": "read_file"}),
        llm(4, 9, parent="tool", layer="in_tool", inp=9000, out=600, id="t1", attrs={"gen_ai.provider.name": "vllm"}),
        sp("subagent research", 10, 20, id="sub", parent="run"),
        llm(11, 19, parent="sub", model="gpt-x", inp=2000, out=500, id="s1",
            attrs={"gen_ai.provider.name": "openai", "gen_ai.usage.reasoning_output_tokens": 300}),
        llm(21, 29, parent="run", inp=12000, out=900, id="m2", attrs={"gen_ai.provider.name": "vllm"}),
        trace_id=A,
    )


def trace_b():
    return tr(
        sp("POST /chat", 100, 110, id="r", kind="server", attrs={"http.request.method": "POST", "http.route": "/chat"}),
        llm(101, 105, parent="r", inp=7500, out=50, id="m1", attrs={"gen_ai.provider.name": "vllm"}),
        sp("execute_tool table", 105, 109, id="tool", parent="r"),
        llm(106, 108, parent="tool", layer="in_tool", inp=1000, out=10, id="t1",
            attrs={"gen_ai.provider.name": "vllm", "app.llm.parent_tool": "analyze_table"}),
        trace_id=B,
    )


def no_llm():
    return tr(sp("GET /health", 200, 200.1, id="h", kind="server", attrs={"http.request.method": "GET",
                                                                       "http.route": "/health"}), trace_id=C)


def test_subtree_tokens_sum_self_and_descendants():
    t = trace_a()
    tot = subtree_tokens(t)
    assert tot["r"] == (8000 + 9000 + 2000 + 12000, 100 + 600 + 500 + 900)
    assert tot["tool"] == (9000, 600) and tot["sub"] == (2000, 500) and tot["m1"] == (8000, 100)
    assert no_llm().spans[0].span_id not in subtree_tokens(no_llm())  # LLM 이 없으면 값 없음


def test_report_totals_layers_tools_routes_models_and_cost():
    r = token_report([trace_a(), trace_b(), no_llm()], [trace_b()], us(0), us(240), INTERNAL, PRICE)
    t = r.totals
    assert (t.requests, t.llm_calls) == (2, 6)  # LLM 을 부른 요청만
    assert (t.input, t.output) == (39500, 2160)
    assert (t.cache_read, t.reasoning) == (6000, 300)
    assert t.avg_input_per_request == 19750.0 and t.min_input_per_call == 1000
    assert t.cost == 2000 / 1e6 * 2.0 + 500 / 1e6 * 8.0 and t.currency == "USD"
    assert (r.previous.input, r.previous.output, r.previous.requests) == (8500, 60, 1)
    layers = {x.layer: (x.llm_calls, x.input) for x in r.by_layer}
    assert layers == {"main": (3, 27500), "in_tool": (2, 10000), "subagent": (1, 2000)}
    assert {x.tool: x.input for x in r.by_tool} == {"read_file": 9000, "analyze_table": 1000}
    assert [(x.route, x.requests, x.input) for x in r.by_route] == [("POST /chat", 2, 39500)]
    models = {x.model: x for x in r.by_model}
    assert models["qwen"].internal is True and models["qwen"].cost is None
    assert models["gpt-x"].internal is False and models["gpt-x"].provider == "openai"
    assert [x.trace_id for x in r.top_requests] == [A, B]
    assert r.top_requests[1].cost is None  # 단가 있는 모델을 안 썼다
    assert r.top_calls[0].span_id == "m2" and r.top_calls[0].layer == "main"
    f = r.fixed_input_estimate
    assert (f.min_input_per_call, f.median_first_call_input, f.samples) == (7500, 7750.0, 2)
    assert len(r.series) == 24 and sum(x.requests for x in r.series) == 2
    assert sum(x.input for x in r.series) == 39500


def test_no_pricing_means_all_costs_null(tmp_path):
    assert load_pricing(tmp_path / "missing.yaml") is None
    (tmp_path / "empty.yaml").write_text("")
    assert load_pricing(tmp_path / "empty.yaml") is None
    r = token_report([trace_a()], [], us(0), us(240), INTERNAL, None)
    assert r.totals.cost is None and r.totals.currency is None
    assert all(m.cost is None for m in r.by_model) and r.previous.cost is None


def test_model_filter_counts_only_that_model():
    r = token_report([trace_a(), trace_b()], [], us(0), us(240), INTERNAL, PRICE, model="gpt-x")
    assert (r.totals.requests, r.totals.llm_calls, r.totals.input) == (1, 1, 2000)


def test_synthesized_open_span_is_not_a_call():
    t = trace_b()
    t.spans.append(sp("chat qwen", 109, 110, id="open", parent="r").model_copy(update={"incomplete": True}))
    assert token_report([t], [], us(0), us(240), INTERNAL, None).totals.llm_calls == 2


def test_1000_requests_under_2s():
    traces = []
    for i in range(1000):
        t = trace_a()
        traces.append(t.model_copy(update={"trace_id": f"{i:032x}"}))
    start = time.perf_counter()
    token_report(traces, traces, us(0), us(240), INTERNAL, PRICE)
    assert time.perf_counter() - start < 2.0


def test_api_tokens_detail_totals_and_sort():
    with TestClient(create_app(store=FakeStore([trace_b(), trace_a(), no_llm()]), web_dir=None)) as c:
        body = c.get("/api/tokens", params={"from": us(0), "to": us(240)}).json()
        assert set(body) == {"totals", "previous", "series", "by_model", "by_layer", "by_tool", "by_route",
                             "top_requests", "top_calls", "fixed_input_estimate"}
        assert body["totals"]["input"] == 39500
        d = c.get(f"/api/traces/{A}").json()
        root = next(s for s in d["spans"] if s["span_id"] == "r")
        assert (root["tokens_in_total"], root["tokens_out_total"]) == (31000, 2100)
        assert root["tokens_in"] is None
        health = c.get(f"/api/traces/{C}").json()["spans"][0]
        assert health["tokens_in_total"] is None
        ids = [r["trace_id"] for r in c.get("/api/traces", params={"sort": "tokens"}).json()]
        assert ids == [A, B, C]
        assert c.get("/api/traces", params={"sort": "cost"}).status_code == 422


def test_sort_tokens_picks_largest_in_window_not_latest():
    # 가장 최근 요청(no_llm)이 아니라 기간 안에서 토큰이 가장 큰 요청을 limit 만큼
    with TestClient(create_app(store=FakeStore([trace_b(), trace_a(), no_llm()]), web_dir=None)) as c:
        ids = [r["trace_id"] for r in c.get("/api/traces", params={"sort": "tokens", "limit": 1}).json()]
        assert ids == [A]
