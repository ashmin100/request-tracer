from tests.factory import sp
from tests.test_service_map import _routed
from tracer.map_routes import node_routes, traces_with_route
from tracer.service_map import Hop, hops


def _hop(target, route, secs, source="web", error=False, in_progress=False):
    s = sp("x", 0, secs).model_copy(update={"in_progress": in_progress})
    return Hop(source, target, s, route, error)


def test_groups_by_target_and_route_sorted_by_calls_then_route():
    hs = {"a": [_hop("ai", "POST /b", 1), _hop("ai", "POST /a", 1), _hop("ai", "GET /c", 1)],
          "b": [_hop("ai", "GET /c", 3), _hop("vllm", "GET /c", 2)]}
    r = node_routes(hs)
    assert [(x.route, x.calls) for x in r["ai"]] == [("GET /c", 2), ("POST /a", 1), ("POST /b", 1)]
    assert r["ai"][0].avg_ms == 2000.0 and r["vllm"][0].calls == 1


def test_timing_skips_in_progress_but_counts_calls():
    hs = {"a": [_hop("ai", "R", 1), _hop("ai", "R", 2), _hop("ai", "R", 3), _hop("ai", "R", 50, in_progress=True)]}
    x = node_routes(hs)["ai"][0]
    assert x.calls == 4 and x.avg_ms == 2000.0 and x.p90_ms == 2800.0
    only_open = node_routes({"a": [_hop("ai", "R", 5, in_progress=True)]})["ai"][0]
    assert only_open.calls == 1 and only_open.avg_ms is None and only_open.p90_ms is None


def test_errors_and_root_hop_counted():
    hs = {"a": [_hop("web", "POST /api/chat", 1, source=None, error=True)],
          "b": [_hop("web", "POST /api/chat", 1, source=None)]}
    x = node_routes(hs)["web"][0]
    assert x.calls == 2 and x.errors == 1


def test_with_real_hops():
    r = node_routes({"a": hops(_routed("a"), {"vllm"})})
    assert [(x.route, x.calls) for x in r["demo-spring"]] == [("POST /api/chat", 1)]
    assert r["elasticsearch"][0].route == "POST /api/chat/text-stream" and r["elasticsearch"][0].errors == 1


def test_traces_with_route_keeps_matching_in_order():
    ts = [_routed("a"), _routed("b"), _routed("c")]
    hs = {t.trace_id: hops(t, {"vllm"}) for t in ts}
    hs["b"] = [h._replace(route="GET /other") for h in hs["b"]]
    assert [t.trace_id for t in traces_with_route(ts, hs, "POST /api/chat")] == ["a", "c"]
    assert traces_with_route(ts, hs, "GET /none") == []


def test_empty():
    assert node_routes({}) == {}
    assert traces_with_route([], {}, "POST /x") == []
