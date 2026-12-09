"""평소 값의 기간(baseline_from_us/to_us 또는 baseline_window)과 비교 조건(baseline_group) 선택."""

import time

import pytest
from fastapi.testclient import TestClient

from main import create_app
from tests.factory import base_spans, llm, sp, tr
from tests.test_api import FakeStore
from tracer.baseline import Baseline
from tracer.model import Trace
from tracer.rules import run_rules

DAY_US = 24 * 3600 * 1_000_000
MIN_US = 60_000_000


def at(t: Trace, start_us: int) -> Trace:
    """trace 전체를 start_us 에서 시작하도록 옮긴다."""
    d = start_us - t.start_us
    spans = [s.model_copy(update={"start_us": s.start_us + d,
                                  "events": [e.model_copy(update={"ts_us": e.ts_us + d}) for e in s.events]})
             for s in t.spans]
    return Trace(trace_id=t.trace_id, spans=spans)


def hexid(name: str) -> str:
    """사람이 읽는 이름을 32자리 16진수 trace id 로."""
    return name.encode().hex().ljust(32, "0")[:32]


TGT = hexid("target")


def req(tid: str, route: str, search_s: float, start_us: int) -> Trace:
    method, path = route.split(" ")
    t = tr(
        sp("POST /api/chat", 0, 5, id=f"{tid}-root", kind="server", service="demo-spring",
           attrs={"http.request.method": method, "http.route": path}),
        sp("agent.run", 0.1, 5, id=f"{tid}-run", parent=f"{tid}-root"),
        sp("es.search", 1, 1 + search_s, id=f"{tid}-q", parent=f"{tid}-run"),
        trace_id=hexid(tid),
    )
    return at(t, start_us)


def c3(causes):
    return [c for c in causes if c["rule_id"] == "C3"]


@pytest.fixture
def now_us():
    return int(time.time() * 1e6) - MIN_US


def client_for(traces):
    return TestClient(create_app(store=FakeStore(traces), web_dir=None))


def test_group_route_compares_only_same_request_path(now_us):
    traces = [req("target", "POST /api/chat", 1.2, now_us)]
    traces += [req(f"a{i}", "POST /api/chat", 1.2, now_us - (i + 1) * MIN_US) for i in range(5)]
    traces += [req(f"b{i}", "POST /api/other", 0.3, now_us - (i + 1) * MIN_US) for i in range(7)]
    with client_for(traces) as c:
        # 같은 구간만: 중앙값 0.3초 → 1.2초는 4배 → 걸림
        [cause] = c3(c.get(f"/api/traces/{TGT}/causes").json())
        ev = cause["evidence"]
        assert cause["span_id"] == "target-q"
        assert ev["baseline_group_requested"] == [] and ev["baseline_group_used"] == []
        assert ev["baseline_samples"] == 13 and ev["baseline_source"] == "data"
        assert ev["baseline_to_us"] - ev["baseline_from_us"] == 168 * 3600 * 1_000_000
        # 같은 요청 경로 안에서만: 평소도 1.2초 → 안 걸림
        assert c3(c.get(f"/api/traces/{TGT}/causes", params={"baseline_group": "route"}).json()) == []
        rows = {r["trace_id"]: r for r in c.get("/api/traces", params={"limit": 50}).json()}
        assert "C3" in rows[TGT]["causes"]
        rows = {r["trace_id"]: r for r in c.get("/api/traces", params={"limit": 50, "baseline_group": "route"}).json()}
        assert "C3" not in rows[TGT]["causes"]


def test_group_falls_back_when_samples_short(now_us):
    # 같은 경로 표본이 4개(대상 포함)뿐이면 경로 조건을 풀고 같은 구간 전체로 비교한다
    traces = [req("target", "POST /api/chat", 1.2, now_us)]
    traces += [req(f"a{i}", "POST /api/chat", 1.2, now_us - (i + 1) * MIN_US) for i in range(3)]
    traces += [req(f"b{i}", "POST /api/other", 0.3, now_us - (i + 1) * MIN_US) for i in range(7)]
    with client_for(traces) as c:
        [cause] = c3(c.get(f"/api/traces/{TGT}/causes", params={"baseline_group": "route,model"}).json())
        ev = cause["evidence"]
        assert ev["baseline_group_requested"] == ["route", "model"]
        assert ev["baseline_group_used"] == []  # model 은 es.search 에 해당 없음, route 는 표본 부족으로 풂
        assert ev["baseline_samples"] == 11


def test_none_source_reports_samples_after_all_conditions_dropped():
    traces = [parse_trace(f"p{i}", "POST /a", "pptx", 2.0) for i in range(2)]
    traces += [parse_trace("q", "POST /b", "xlsx", 2.0)]
    lk = Baseline.from_traces(traces, group=("route", "file_ext")).lookup("duration:ai-server:parse x", target=TARGET)
    assert (lk.source, lk.samples, lk.used) == ("none", 3, [])


def test_errors_and_service_map_follow_baseline_choice(now_us):
    traces = [req("target", "POST /api/chat", 1.2, now_us)]
    traces[0].spans[2] = traces[0].spans[2].model_copy(update={"error": True, "error_message": "timeout"})
    traces += [req(f"a{i}", "POST /api/chat", 1.2, now_us - (i + 1) * MIN_US) for i in range(5)]
    traces += [req(f"b{i}", "POST /api/other", 0.3, now_us - (i + 1) * MIN_US) for i in range(7)]
    with client_for(traces) as c:
        [g] = c.get("/api/errors").json()
        assert g["rule_id"] == "C3"
        [g] = c.get("/api/errors", params={"baseline_group": "route"}).json()
        assert g["rule_id"] is None
        node = lambda m: {n["name"]: n for n in m["nodes"]}["elasticsearch"]  # noqa: E731  es.search 는 ES 가상 노드
        assert node(c.get("/api/service-map").json())["cause_ratio"] > 0
        assert node(c.get("/api/service-map", params={"baseline_group": "route"}).json())["cause_ratio"] == 0
        for path in ["/api/errors", "/api/service-map"]:
            assert c.get(path, params={"baseline_window": 7}).status_code == 422


def test_window_drops_old_samples(now_us):
    traces = [req("target", "POST /api/chat", 1.2, now_us)]
    traces += [req(f"old{i}", "POST /api/chat", 0.3, now_us - 10 * DAY_US - i * MIN_US) for i in range(5)]
    with client_for(traces) as c:
        [month] = c3(c.get(f"/api/traces/{TGT}/causes", params={"baseline_window": 720}).json())
        assert month["evidence"]["baseline_samples"] == 6
        # 7일이면 10일 전 표본이 빠져 1개만 남는다 → 표본 부족이라 C3 는 걸지 않는다
        assert c3(c.get(f"/api/traces/{TGT}/causes", params={"baseline_window": 168}).json()) == []


def test_explicit_range_wins_over_window(now_us):
    traces = [req("target", "POST /api/chat", 1.2, now_us)]
    traces += [req(f"old{i}", "POST /api/chat", 0.3, now_us - 10 * DAY_US - i * MIN_US) for i in range(5)]
    lo, hi = now_us - 11 * DAY_US, now_us - 9 * DAY_US
    with client_for(traces) as c:
        params = {"baseline_from_us": lo, "baseline_to_us": hi, "baseline_window": 1}
        [cause] = c3(c.get(f"/api/traces/{TGT}/causes", params=params).json())
        ev = cause["evidence"]
        assert (ev["baseline_from_us"], ev["baseline_to_us"]) == (lo, hi)
        assert ev["baseline_samples"] == 5
        info = c.get(f"/api/traces/{TGT}", params=params).json()["baseline"]
        assert info["requested_from_us"] == lo and info["requested_to_us"] == hi
        assert info["traces_scanned"] == 5 and info["max_traces"] == 300
        assert info["actual_earliest_us"] == min(t.start_us for t in traces[1:])


def test_overview_reports_actual_range(now_us):
    traces = [req("t0", "POST /api/chat", 0.3, now_us), req("t1", "POST /api/chat", 0.3, now_us - 2 * DAY_US)]
    with client_for(traces) as c:
        info = c.get("/api/overview", params={"baseline_window": 720}).json()["baseline"]
        assert info["requested_to_us"] - info["requested_from_us"] == 720 * 3600 * 1_000_000
        assert info["actual_earliest_us"] == now_us - 2 * DAY_US
        assert info["traces_scanned"] == 2


def test_max_traces_option(now_us):
    store = FakeStore([req("target", "POST /api/chat", 1.2, now_us)])
    with TestClient(create_app(store=store, web_dir=None)) as c:
        assert c.get(f"/api/traces/{TGT}").json()["baseline"]["max_traces"] == 300
        info = c.get(f"/api/traces/{TGT}", params={"baseline_max_traces": 1000}).json()["baseline"]
        assert info["max_traces"] == 1000
        assert any(call["limit"] == 1000 for call in store.calls)
        n = len(store.calls)
        c.get(f"/api/traces/{TGT}", params={"baseline_max_traces": 3000})  # 상한마다 캐시가 따로다
        assert any(call["limit"] == 3000 for call in store.calls[n:])


def test_invalid_options_are_422(now_us):
    bad = [{"baseline_window": 100}, {"baseline_max_traces": 500}, {"baseline_group": "user"}, {"baseline_group": "route,,x"},
           {"baseline_from_us": now_us}, {"baseline_from_us": now_us, "baseline_to_us": now_us - 1}]
    with client_for([req("target", "POST /api/chat", 1.2, now_us)]) as c:
        for path in ["/api/traces", f"/api/traces/{TGT}", f"/api/traces/{TGT}/causes", "/api/overview",
                     "/api/stats/spans"]:
            for p in bad:
                assert c.get(path, params=p).status_code == 422, (path, p)
            ok = {"baseline_window": 24, "baseline_group": "route,model,file_ext", "baseline_max_traces": 3000}
            assert c.get(path, params=ok).status_code == 200, path


def test_stats_spans_split_by_requested_group(now_us):
    traces = [req(f"a{i}", "POST /api/chat", 1.2, now_us - i * MIN_US) for i in range(3)]
    traces += [req(f"b{i}", "POST /api/other", 0.3, now_us - i * MIN_US) for i in range(2)]
    with client_for(traces) as c:
        rows = c.get("/api/stats/spans", params={"name": "es.search", "baseline_group": "route"}).json()
        by = {r["route"]: r for r in rows}
        assert by["POST /api/chat"]["count"] == 3 and by["POST /api/other"]["count"] == 2
        [all_] = c.get("/api/stats/spans", params={"name": "es.search"}).json()
        assert all_["count"] == 5 and all_["route"] is None


# 평소 값 객체 단위 테스트

def parse_trace(tid, route, ext, seconds):
    method, path = route.split(" ")
    return tr(
        sp(route, 0, 30, id=f"{tid}r", kind="server", attrs={"http.request.method": method, "http.route": path}),
        sp("parse x", 1, 1 + seconds, parent=f"{tid}r", attrs={"app.file.ext": ext}),
        trace_id=tid,
    )


TARGET = {"route": "POST /a", "model": None, "file_ext": "pptx"}


def test_fallback_drops_condition_that_adds_most_samples():
    traces = [parse_trace(f"p{i}", "POST /a", "pptx", 2.0) for i in range(3)]  # 경로·형식 모두 같음: 3개
    traces += [parse_trace(f"q{i}", "POST /a", "xlsx", 9.0) for i in range(3)]  # 같은 경로, 다른 형식
    traces += [parse_trace(f"r{i}", "POST /b", "pptx", 0.5) for i in range(5)]  # 다른 경로, 같은 형식
    b = Baseline.from_traces(traces, group=("route", "model", "file_ext"))
    lk = b.lookup("duration:ai-server:parse x", target=TARGET)
    # 형식을 풀면 6개, 경로를 풀면 8개 → 경로를 먼저 푼다
    assert lk.used == ["file_ext"] and lk.samples == 8 and lk.value == 500.0


def test_fallback_tie_uses_fixed_order_file_ext_first():
    traces = [parse_trace(f"p{i}", "POST /a", "pptx", 2.0) for i in range(3)]
    traces += [parse_trace(f"q{i}", "POST /a", "xlsx", 9.0) for i in range(3)]  # 형식을 풀면 6개
    traces += [parse_trace(f"r{i}", "POST /b", "pptx", 0.5) for i in range(3)]  # 경로를 풀면 6개
    lk = Baseline.from_traces(traces, group=("route", "file_ext")).lookup("duration:ai-server:parse x", target=TARGET)
    assert lk.used == ["route"] and lk.samples == 6


def test_fallback_recomputes_each_step():
    # 형식을 풀면 4개, 경로를 풀면 4개(동률 → 형식 먼저) → 아직 모자라 경로도 푼다 → 전부
    traces = [parse_trace(f"p{i}", "POST /a", "pptx", 2.0) for i in range(3)]
    traces += [parse_trace("q", "POST /a", "xlsx", 9.0), parse_trace("r", "POST /b", "pptx", 0.5),
               parse_trace("s", "POST /b", "xlsx", 0.5)]
    lk = Baseline.from_traces(traces, group=("route", "file_ext")).lookup("duration:ai-server:parse x", target=TARGET)
    assert lk.used == [] and lk.samples == 6


def test_model_condition_only_for_llm_spans():
    traces = [tr(sp("POST /chat", 0, 9, id=f"m{i}r", kind="server"),
                 llm(1, 6, parent=f"m{i}r", model="qwen", out=400, ft=2), trace_id=f"m{i}") for i in range(5)]
    traces += [tr(sp("POST /chat", 0, 9, id=f"g{i}r", kind="server"),
                  llm(1, 3, parent=f"g{i}r", model="gpt", out=400, ft=2), trace_id=f"g{i}") for i in range(5)]
    b = Baseline.from_traces(traces, group=("model",))
    lk = b.lookup("duration:ai-server:chat qwen", target={"route": None, "model": "qwen", "file_ext": None})
    assert lk.used == ["model"] and lk.samples == 5


def test_default_source_evidence_reports_samples_actually_found():
    t = tr(*base_spans(40), sp("agent.prepare", 0, 6, id="prep", parent="run"))
    [c] = [x for x in run_rules(t, Baseline({"duration:ai-server:agent.prepare": [800.0] * 3}), [])
           if x.rule_id == "R10"]
    assert c.evidence["baseline_samples"] == 3 and c.evidence["baseline_source"] == "default"
    [c] = [x for x in run_rules(t, Baseline({}), []) if x.rule_id == "R10"]
    ev = c.evidence
    assert ev["baseline_samples"] == 0 and ev["baseline_source"] == "default"
    assert ev["baseline_group_requested"] == [] and ev["baseline_group_used"] == []
    assert "baseline_from_us" in ev and "baseline_to_us" in ev


def test_stats_spans_with_from_to_uses_that_period_over_baseline(now_us):
    # 현황은 고른 기간(from/to)으로 구간을 센다. 화면이 평소 기준(baseline_*)을 늘 덧붙여도 기간·상한·나누기를 바꾸지 않는다
    traces = [req(f"a{i}", "POST /api/chat", 1.2, now_us - i * MIN_US) for i in range(3)]
    traces += [req(f"b{i}", "POST /api/other", 0.3, now_us - i * MIN_US) for i in range(2)]
    store = FakeStore(traces)
    frm = now_us - 3600 * 10**6
    with TestClient(create_app(store=store, web_dir=None)) as c:
        n = len(store.calls)
        rows = c.get("/api/stats/spans", params={"name": "es.search", "from": frm, "to": now_us, "baseline_window": 168,
                                                 "baseline_group": "route", "baseline_max_traces": 300}).json()
        call = store.calls[n]
        assert (call["start_us"], call["end_us"], call["limit"]) == (frm, now_us, 1000)
        assert [(r["route"], r["count"]) for r in rows] == [(None, 5)]
