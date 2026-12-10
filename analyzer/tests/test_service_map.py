from tests.factory import sp, tr
from tracer.rules import Cause
from tracer.service_map import build_service_map, hops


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


def _routed(tid):
    """웹 서버(주소 칸 있음) → AI 서버(주소 칸 있음) → 사내 모델·검색 저장소. 웹 서버 안의 HTTP 클라이언트는 경계가 아니다."""
    return tr(
        sp("POST /api/chat", 0, 10, id=f"{tid}s", service="demo-spring", kind="server",
           attrs={"http.route": "/api/chat", "http.request.method": "POST"}),
        sp("POST", 0.2, 9.8, id=f"{tid}sc", parent=f"{tid}s", service="demo-spring", kind="client"),
        sp("POST /api/chat/text-stream", 0.3, 9.7, id=f"{tid}a", parent=f"{tid}sc", service="ai-server",
           kind="server", attrs={"http.route": "/api/chat/text-stream", "http.method": "POST"}),
        sp("agent.run", 1, 9, id=f"{tid}r", parent=f"{tid}a"),
        sp("chat qwen", 1, 3, id=f"{tid}l", parent=f"{tid}r", kind="client", attrs={"gen_ai.provider.name": "vllm"}),
        sp("es.search", 4, 4.5, id=f"{tid}e", parent=f"{tid}r", kind="client", error=True),
        sp("POST", 4.1, 4.4, id=f"{tid}eh", parent=f"{tid}e", kind="client"),
        trace_id=tid,
    )


def test_hops_cross_node_boundaries_in_start_order_with_route():
    hs = hops(_routed("a"), {"vllm"})
    assert [(h.source, h.target) for h in hs] == [
        (None, "demo-spring"), ("demo-spring", "ai-server"), ("ai-server", "vllm"), ("ai-server", "elasticsearch")]
    # 자기 SERVER span 의 주소, 없으면 가장 가까운 위쪽 SERVER span 의 주소
    assert [h.route for h in hs] == ["POST /api/chat", "POST /api/chat/text-stream",
                                     "POST /api/chat/text-stream", "POST /api/chat/text-stream"]
    assert [h.span.span_id for h in hs] == ["as", "aa", "al", "ae"]
    assert [h.error for h in hs] == [False, False, False, True]


def test_hops_route_falls_back_to_span_name_without_http_route():
    t = one("a")  # 주소 칸(http.route)이 없는 기록
    hs = hops(t, {"vllm"})
    assert hs[0].target == "demo-front" and hs[0].route == "documentLoad"
    assert next(h for h in hs if h.target == "ai-server").route == "POST /chat"
    assert next(h for h in hs if h.target == "elasticsearch").error is True


def test_map_carries_routes_flow_and_security():
    traces = [_routed("a"), _routed("b"), one("c")]
    m = build_service_map(traces, {}, internal_providers={"vllm"})
    nodes = {n.name: n for n in m.nodes}
    assert [(r.route, r.calls) for r in nodes["ai-server"].routes] == [("POST /api/chat/text-stream", 2), ("POST /chat", 1)]
    assert nodes["vllm"].routes[0].route == "POST /api/chat/text-stream"
    assert nodes["ai-server"].security is not None and nodes["ai-server"].security.requests == 3
    assert m.flow is not None and m.flow.route == "POST /api/chat" and m.flow.picked_from == 3  # 주소 칸이 없으면 span 이름
    assert [(s.source, s.target) for s in m.flow.steps][:2] == [("demo-spring", "ai-server"), ("ai-server", "vllm")]


def test_map_route_filter_keeps_only_requests_through_that_route():
    m = build_service_map([_routed("a"), one("c")], {}, internal_providers={"vllm"}, route="POST /chat")
    nodes = {n.name: n for n in m.nodes}
    assert "demo-front" in nodes and nodes["ai-server"].calls == 1
    assert [r.route for r in nodes["ai-server"].routes] == ["POST /chat"]
    empty = build_service_map([_routed("a")], {}, internal_providers={"vllm"}, route="GET /none")
    assert empty.nodes == [] and empty.edges == [] and empty.flow is None


def test_hops_route_stays_within_own_service():
    # AI 서버 입구에 주소 칸이 없으면 웹 서버 주소를 빌려 오지 않고, 같은 서비스의 입구 이름을 쓴다
    t = tr(
        sp("POST /api/chat", 0, 5, id="r", service="demo-spring", kind="server",
           attrs={"http.route": "/api/chat", "http.request.method": "POST"}),
        sp("POST /chat", 0.5, 4.5, id="a", parent="r", service="ai-server", kind="server"),
        sp("chat m", 1, 2, id="l", parent="a", service="ai-server", kind="client",
           attrs={"gen_ai.provider.name": "vllm"}),
    )
    by = {h.target: h.route for h in hops(t, {"vllm"})}
    assert by == {"demo-spring": "POST /api/chat", "ai-server": "POST /chat", "vllm": "POST /chat"}


def test_map_routes_skip_cors_preflight_only_traces():
    # 브라우저 사전 확인(OPTIONS)만 있는 추적은 보안 숫자처럼 주소 목록에서도 뺀다
    pre = tr(sp("OPTIONS /api/chat", 0, 0.01, id="p", service="demo-spring", kind="server",
                attrs={"http.route": "/api/chat", "http.request.method": "OPTIONS"}), trace_id="p")
    m = build_service_map([_routed("a"), pre], {}, internal_providers={"vllm"})
    assert [r.route for r in next(n for n in m.nodes if n.name == "demo-spring").routes] == ["POST /api/chat"]


def test_map_flow_is_labeled_with_chosen_route_when_filtered():
    m = build_service_map([_routed("a"), _routed("b")], {}, internal_providers={"vllm"},
                          route="POST /api/chat/text-stream")
    assert m.flow is not None and m.flow.route == "POST /api/chat/text-stream" and m.flow.picked_from == 2


def test_route_filter_counts_the_same_requests_as_the_route_list():
    # 주소 줄의 숫자와 그 줄을 눌러 다시 그린 지도의 숫자가 같아야 한다(서버 기동 때 부른 호출은 둘 다 뺀다)
    llm = {"gen_ai.provider.name": "vllm"}
    user = tr(sp("POST /api/chat", 0, 10, id="us", service="demo-spring", kind="server",
                 attrs={"http.route": "/api/chat", "http.request.method": "POST"}),
              sp("chat qwen", 1, 3, id="ul", service="ai-server", kind="client", attrs=llm), trace_id="u")
    warm = tr(sp("chat qwen", 0, 1, id="wl", service="ai-server", kind="client", attrs=llm), trace_id="w")
    m = build_service_map([user, warm], {}, internal_providers={"vllm"})
    row = next(n for n in m.nodes if n.name == "vllm").routes[0]
    f = build_service_map([user, warm], {}, internal_providers={"vllm"}, route=row.route)
    assert row.calls == 1 and next(n for n in f.nodes if n.name == "vllm").calls == row.calls
