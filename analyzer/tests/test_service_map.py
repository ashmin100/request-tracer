from tests.factory import sp, tr
from tracer.rules import Cause
from tracer.service_map import build_service_map


def one(tid, slow_llm=False):
    return tr(
        sp("documentLoad", 0, 10, id=f"{tid}f", service="demo-front", kind="client"),
        sp("POST /api/chat", 0.1, 9.9, id=f"{tid}s", parent=f"{tid}f", service="demo-spring", kind="server"),
        sp("POST", 0.2, 9.8, id=f"{tid}sc", parent=f"{tid}s", service="demo-spring", kind="client"),
        sp("POST /chat", 0.3, 9.7, id=f"{tid}a", parent=f"{tid}sc", service="ai-server", kind="server"),
        sp("chat qwen", 1, 5 if slow_llm else 3, id=f"{tid}l", parent=f"{tid}a", kind="client",
           attrs={"gen_ai.provider.name": "vllm"}),
        sp("es.write", 6, 6.5, id=f"{tid}e", parent=f"{tid}a", kind="client", error=True, msg="timeout"),
        sp("file.download", 5, 5.5, id=f"{tid}d", parent=f"{tid}a", kind="client"),
        trace_id=tid,
    )


def test_nodes_and_edges_cross_service_and_virtual_targets():
    causes = {"a": [Cause(span_id="al", rule_id="R1", severity="high", message="m", evidence={})]}
    m = build_service_map([one("a", slow_llm=True), one("b")], causes, internal_providers={"vllm"})
    nodes = {n.name: n for n in m.nodes}
    assert set(nodes) == {"demo-front", "demo-spring", "ai-server", "vllm", "elasticsearch", "file-server"}
    edges = {(e.source, e.target): e for e in m.edges}
    assert edges[("demo-front", "demo-spring")].calls == 2
    assert edges[("demo-spring", "ai-server")].avg_ms == 9400.0
    assert edges[("ai-server", "vllm")].avg_ms == 3000.0
    assert ("ai-server", "elasticsearch") in edges and ("ai-server", "file-server") in edges
    assert nodes["vllm"].cause_ratio == 0.5 and nodes["vllm"].kind == "llm"
    assert nodes["elasticsearch"].error_ratio == 1.0
    assert nodes["demo-spring"].cause_ratio == 0.0


def test_empty():
    m = build_service_map([], {}, internal_providers=set())
    assert m.nodes == [] and m.edges == []


def _rich(tid, llm_s=3.0, search=False, start=0.0):
    """웹 서버 → AI 서버 → (사내 모델·외부 모델·검색 저장소·DB·웹 검색). 시각은 start 기준 초."""
    o = start
    spans = [
        sp("POST /api/chat", o, o + 10, id=f"{tid}s", service="demo-spring", kind="server",
           attrs={"app.request.query": f"질문 {tid}"}),
        sp("SELECT demo.accounts", o + 0.1, o + 0.3, id=f"{tid}db", parent=f"{tid}s", service="demo-spring",
           kind="client", attrs={"db.system": "h2"}),
        sp("POST /chat", o + 0.5, o + 9.5, id=f"{tid}a", parent=f"{tid}s", service="ai-server", kind="server"),
        sp("agent.run", o + 1, o + 9, id=f"{tid}r", parent=f"{tid}a"),
        sp("chat qwen", o + 1, o + 1 + llm_s, id=f"{tid}l", parent=f"{tid}r", kind="client",
           attrs={"gen_ai.provider.name": "vllm"}),
        sp("chat gpt", o + 5, o + 6, id=f"{tid}o", parent=f"{tid}r", kind="client",
           attrs={"gen_ai.provider.name": "openai"}),
        sp("es.search", o + 6, o + 6.5, id=f"{tid}e", parent=f"{tid}r", kind="client"),
        sp("POST", o + 6.1, o + 6.4, id=f"{tid}eh", parent=f"{tid}e", kind="client"),  # ES 호출 안의 HTTP
    ]
    if search:
        spans.append(sp("execute_tool tavily_search", o + 7, o + 8, id=f"{tid}w", parent=f"{tid}r",
                        attrs={"gen_ai.tool.name": "tavily_search"}))
    return tr(*spans, trace_id=tid)


def test_outside_targets_db_and_web_search_become_nodes():
    m = build_service_map([_rich("a", search=True), _rich("b")], {}, internal_providers={"vllm"})
    nodes = {n.name: n for n in m.nodes}
    assert nodes["openai"].external and not nodes["vllm"].external and not nodes["ai-server"].external
    assert nodes["web-search"].kind == "search" and nodes["web-search"].external and nodes["web-search"].calls == 1
    assert nodes["database"].kind == "db" and nodes["database"].calls == 2
    edges = {(e.source, e.target) for e in m.edges}
    assert ("ai-server", "web-search") in edges and ("demo-spring", "database") in edges
    # 검색 저장소 호출 안의 HTTP 구간은 검색 저장소 쪽으로 본다(거꾸로 가는 선이 생기지 않게)
    assert ("elasticsearch", "ai-server") not in edges


def test_node_and_edge_timing():
    m = build_service_map([_rich("a", llm_s=2), _rich("b", llm_s=4), _rich("c", llm_s=6)], {},
                          internal_providers={"vllm"})
    nodes = {n.name: n for n in m.nodes}
    assert nodes["vllm"].avg_ms == 4000.0 and nodes["vllm"].p90_ms == 5600.0
    assert nodes["demo-spring"].avg_ms == 10000.0
    e = next(e for e in m.edges if (e.source, e.target) == ("ai-server", "vllm"))
    assert e.p90_ms == 5600.0 and e.errors == 0


def test_slow_steps_rank_by_own_time_excluding_children():
    m = build_service_map([_rich("a", llm_s=2), _rich("b", llm_s=2)], {}, internal_providers={"vllm"})
    ai = next(n for n in m.nodes if n.name == "ai-server")
    steps = {s.name: s for s in ai.slow_steps}
    # agent.run 8초 중 자식(모델 2초·외부 모델 1초·검색 저장소 0.5초)을 뺀 4.5초가 직접 쓴 시간
    assert steps["agent.run"].own_avg_ms == 4500.0 and steps["agent.run"].calls == 2
    # POST /chat 9초 중 agent.run 8초를 뺀 1초
    assert steps["POST /chat"].own_avg_ms == 1000.0
    assert [s.name for s in ai.slow_steps] == ["agent.run", "POST /chat"]
    assert len(ai.slow_steps) <= 5


def test_slow_traces_and_causes_per_node():
    traces = [_rich("a", llm_s=2), _rich("b", llm_s=6, start=100), _rich("c", llm_s=4, start=200)]
    causes = {"b": [Cause(span_id="bl", rule_id="R1", severity="high", message="m", evidence={})],
              "c": [Cause(span_id="cl", rule_id="R1", severity="high", message="m", evidence={}),
                    Cause(span_id="cl", rule_id="R3", severity="mid", message="m", evidence={})]}
    m = build_service_map(traces, causes, internal_providers={"vllm"})
    v = next(n for n in m.nodes if n.name == "vllm")
    assert [t.trace_id for t in v.slow_traces] == ["b", "c", "a"]
    assert v.slow_traces[0].ms == 6000.0 and v.slow_traces[0].query == "질문 b"
    assert [(c.rule_id, c.requests) for c in v.causes] == [("R1", 2), ("R3", 1)]
