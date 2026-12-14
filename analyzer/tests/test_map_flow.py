from tests.factory import sp, tr
from tracer.map_flow import representative_flow
from tracer.model import Trace
from tracer.service_map import Hop, hops


def _t(tid, s, route="/api/chat"):
    """route 로 들어와 s 초 걸린 요청."""
    return tr(sp("POST", 0, s, id=f"{tid}s", service="web", kind="server",
                 attrs={"http.route": route, "http.request.method": "POST"}), trace_id=tid)


def _hops(t):
    s = t.spans[0]
    return [Hop(None, "web", s, "POST /x", False), Hop("web", "ai", s, "POST /x", False)]


def _flow(traces, hops_by_trace=None):
    hb = hops_by_trace if hops_by_trace is not None else {t.trace_id: _hops(t) for t in traces}
    return representative_flow(traces, hb, lambda t: t.total_ms)


def test_picks_median_of_odd_count():
    f = _flow([_t("a", 3), _t("b", 1), _t("c", 2)])
    assert f.trace_id == "c" and f.picked_from == 3 and f.total_ms == 2000.0 and f.route == "POST /api/chat"


def test_picks_lower_median_of_even_count_with_trace_id_tiebreak():
    assert _flow([_t("a", 4), _t("b", 1), _t("c", 3), _t("d", 2)]).trace_id == "d"
    assert _flow([_t("b", 1), _t("a", 1)]).trace_id == "a"


def test_most_common_route_then_route_ascending():
    f = _flow([_t("a", 1, "/y"), _t("b", 5, "/x"), _t("c", 9, "/x")])
    assert f.route == "POST /x" and f.picked_from == 2 and f.trace_id == "b"
    assert _flow([_t("a", 1, "/b"), _t("b", 1, "/a")]).route == "POST /a"


def test_skips_in_progress_traces_traces_without_crossing_and_routeless():
    busy = _t("a", 1).model_copy(update={"in_progress": True})
    alone = _t("b", 1)
    empty = Trace(trace_id="c", spans=[])
    hb = {"a": _hops(busy), "b": _hops(alone)[:1], "c": [Hop(None, "web", alone.spans[0], "x", False),
                                                         Hop("web", "ai", alone.spans[0], "x", False)]}
    assert _flow([busy, alone, empty], hb) is None
    ok = _t("d", 2)
    hb["d"] = _hops(ok)
    f = _flow([busy, alone, empty, ok], hb)
    assert f.trace_id == "d" and f.picked_from == 1


def test_no_traces():
    assert _flow([]) is None


def test_merges_consecutive_same_edge_only_and_counts_names_by_display_name():
    t = tr(
        sp("POST /chat", 0, 10, id="r", service="ai", kind="server", attrs={"app.request.query": "질문" * 50}),
        sp("POST", 1, 2, id="l1", parent="r", kind="client", attrs={"url.full": "http://llm/v1/chat/123"}),
        sp("POST", 2, 3.5, id="l2", parent="r", kind="client", attrs={"url.full": "http://llm/v1/chat/456"},
           error=True),
        sp("chat qwen", 4, 4.25, id="l3", parent="r", kind="client"),
        sp("es.search", 5, 5.5, id="e", parent="r", kind="client"),
        sp("chat qwen", 6, 9, id="l4", parent="r", kind="client"),
        trace_id="t",
    )
    by = {s.span_id: s for s in t.spans}
    by["l4"] = by["l4"].model_copy(update={"in_progress": True})
    hs = [Hop(None, "ai", by["r"], "x", False), Hop("ai", "llm", by["l1"], "x", False),
          Hop("ai", "llm", by["l2"], "x", True), Hop("ai", "llm", by["l3"], "x", False),
          Hop("ai", "es", by["e"], "x", False), Hop("ai", "llm", by["l4"], "x", False)]
    f = _flow([t], {"t": hs})
    assert [(s.source, s.target, s.calls) for s in f.steps] == [("ai", "llm", 3), ("ai", "es", 1), ("ai", "llm", 1)]
    first = f.steps[0]
    assert first.ms == 2750.0 and first.errors == 1
    assert first.names == {"POST /v1/chat/{id}": 2, "chat qwen": 1}
    assert f.steps[2].ms == 0  # 끝나지 않은 구간은 시간을 더하지 않는다
    assert f.query == "질문" * 40


def test_with_real_hops():
    t = tr(
        sp("POST /api/chat", 0, 10.000444, id="s", service="demo-spring", kind="server",
           attrs={"http.route": "/api/chat", "http.request.method": "POST"}),
        sp("POST", 0.2, 9.8, id="sc", parent="s", service="demo-spring", kind="client"),
        sp("POST /chat", 0.3, 9.7, id="a", parent="sc", service="ai-server", kind="server"),
        sp("chat qwen", 1, 3, id="l", parent="a", kind="client", attrs={"gen_ai.provider.name": "vllm"}),
        trace_id="t",
    )
    f = _flow([t], {"t": hops(t, {"vllm"})})
    assert [(s.source, s.target, s.ms) for s in f.steps] == [
        ("demo-spring", "ai-server", 9400.0), ("ai-server", "vllm", 2000.0)]
    assert f.total_ms == 10000.44 and f.query is None


def test_step_time_counts_overlapping_calls_once():
    # 동시에 나간 검색 3건(각 1초)은 3초가 아니라 겹친 구간을 한 번만 센 1.5초
    t = tr(
        sp("POST /chat", 0, 10, id="r", service="ai", kind="server"),
        sp("es.search", 1, 2, id="e1", parent="r", kind="client"),
        sp("es.search", 1, 2, id="e2", parent="r", kind="client"),
        sp("es.search", 1.5, 2.5, id="e3", parent="r", kind="client"),
        trace_id="t",
    )
    by = {s.span_id: s for s in t.spans}
    hs = [Hop(None, "ai", by["r"], "x", False)] + [Hop("ai", "es", by[i], "x", False) for i in ("e1", "e2", "e3")]
    step = _flow([t], {"t": hs}).steps[0]
    assert (step.calls, step.ms) == (3, 1500.0)


def test_skips_incomplete_traces():
    # 끊긴 요청은 남은 조각 길이만 잡혀 실제보다 짧으므로 후보에서 뺀다
    cut = _t("a", 0.1).model_copy(update={"incomplete": True})
    f = _flow([cut, _t("b", 2), _t("c", 3)])
    assert f.picked_from == 2 and f.trace_id == "b"


def test_given_route_is_the_label_and_all_traces_are_candidates():
    ts = [_t("a", 1, "/y"), _t("b", 2, "/x"), _t("c", 3, "/x")]
    f = representative_flow(ts, {t.trace_id: _hops(t) for t in ts}, lambda t: t.total_ms, route="POST /picked")
    assert f.route == "POST /picked" and f.picked_from == 3 and f.trace_id == "b"
