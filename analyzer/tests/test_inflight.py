"""진행 중인 요청·구간: span.started 표시로 아직 안 끝난 구간을 합성하고, 루트 없는 trace 를 진행 중/끊김으로 본다."""

from fastapi.testclient import TestClient

from main import create_app
from tests.factory import llm, sp, tr, us
from tests.test_api import FakeStore
from tracer.inflight import materialize

GRACE_US = 600 * 1_000_000
RUN = "1" * 32
ORPHAN = "2" * 32
DONE = "3" * 32


def marker(open_id, name, kind, start_s, parent="run", at=None):
    return sp("span.started", at if at is not None else start_s, at if at is not None else start_s,
              parent=parent, attrs={"app.inflight.span_id": open_id, "app.inflight.name": name,
                                    "app.inflight.kind": kind, "app.inflight.start_us": us(start_s)})


def running_trace():
    # 루트가 아직 안 끝나 도착하지 않았다. 끝난 준비 구간과, 열려 있는 LLM 구간의 표시만 있다
    return tr(
        sp("agent.prepare", 1, 2, parent="run"),
        marker("open-llm", "chat qwen", "llm", 2.5),
        trace_id=RUN,
    )


def test_marker_only_synthesizes_in_progress_span():
    t = materialize(running_trace(), now_us=us(12.5), grace_us=GRACE_US)
    names = [s.name for s in t.spans]
    assert "span.started" not in names
    [open_span] = [s for s in t.spans if s.span_id == "open-llm"]
    assert open_span.in_progress is True and open_span.name == "chat qwen"
    assert open_span.duration_us == 10_000_000 and open_span.start_us == us(2.5)
    assert open_span.parent_id == "run" and open_span.attrs["app.inflight.kind"] == "llm"
    assert t.in_progress is True and t.incomplete is False


def test_real_span_arrived_drops_marker():
    t = tr(sp("POST /chat", 0, 10, id="run", kind="server"), marker("l", "chat qwen", "llm", 2.5),
           llm(2.5, 9, id="l"), trace_id=DONE)
    m = materialize(t, now_us=us(11), grace_us=GRACE_US)
    assert [s.name for s in m.spans].count("span.started") == 0
    assert [s.span_id for s in m.spans if s.in_progress] == []
    assert m.in_progress is False and m.incomplete is False


def test_rootless_trace_is_in_progress_within_grace_then_incomplete():
    t = tr(sp("agent.prepare", 1, 2, parent="missing-root"), trace_id=ORPHAN)
    m = materialize(t, now_us=us(2 + 599), grace_us=GRACE_US)
    assert (m.in_progress, m.incomplete) == (True, False)
    m = materialize(t, now_us=us(2 + 601), grace_us=GRACE_US)
    assert (m.in_progress, m.incomplete) == (False, True)


def test_open_marker_after_grace_becomes_incomplete():
    # 서버가 죽어 열린 구간이 끝나지 않았다: 마지막 활동(표시 시작 2.5초) 뒤 grace 를 넘기면 끊김
    m = materialize(running_trace(), now_us=us(2.5 + 601), grace_us=GRACE_US)
    assert (m.in_progress, m.incomplete) == (False, True)
    [open_span] = [s for s in m.spans if s.span_id == "open-llm"]
    assert (open_span.in_progress, open_span.incomplete) == (False, True)
    assert open_span.duration_us == 0  # 막대는 마지막 활동 시각까지


def test_last_activity_is_latest_span_end_or_marker_start():
    t = tr(sp("agent.prepare", 1, 2, parent="run"), marker("open-llm", "chat qwen", "llm", 0.5),
           sp("execute_tool x", 3, 50, parent="run"), trace_id=RUN)
    m = materialize(t, now_us=us(50 + 599), grace_us=GRACE_US)
    assert m.in_progress is True
    m = materialize(t, now_us=us(50 + 601), grace_us=GRACE_US)
    assert m.incomplete is True
    [open_span] = [s for s in m.spans if s.span_id == "open-llm"]
    assert open_span.duration_us == 49_500_000  # 0.5초 → 마지막 활동 50초


def test_long_quiet_llm_wait_stays_in_progress():
    # LLM 타임아웃(130초 이상) 같은 오래 조용한 정상 요청은 기본 grace 600초 안에서 진행 중
    m = materialize(running_trace(), now_us=us(2.5 + 130), grace_us=GRACE_US)
    assert (m.in_progress, m.incomplete) == (True, False)


def app_with(traces, now_s):
    app = create_app(store=FakeStore(traces), web_dir=None)
    app.state.analyzer.clock = lambda: us(now_s) / 1e6
    return app


def finished():
    return tr(sp("POST /chat", 0, 4, id="r", kind="server"), sp("agent.prepare", 0.5, 1.5, parent="r"),
              trace_id=DONE)


def test_api_list_and_detail_show_progress():
    with TestClient(app_with([running_trace(), finished()], now_s=12.5)) as c:
        rows = {r["trace_id"]: r for r in c.get("/api/traces").json()}
        row = rows[RUN]
        assert row["in_progress"] is True and row["incomplete"] is False
        assert row["root_name"] == "agent.prepare"  # 도착한 것 중 가장 바깥
        assert row["total_ms"] == 11500.0  # 지금 − 가장 이른 시작
        assert rows[DONE]["in_progress"] is False
        r = c.get(f"/api/traces/{RUN}")
        assert r.headers["cache-control"] == "no-store"
        d = r.json()
        assert d["in_progress"] is True
        open_span = next(s for s in d["spans"] if s["span_id"] == "open-llm")
        assert open_span["in_progress"] is True and open_span["kind_group"] == "llm"
        assert all(s["name"] != "span.started" for s in d["spans"])
        assert all(c_["provisional"] is True for c_ in d["causes"])
        assert c.get(f"/api/traces/{DONE}").json()["causes"] == [] or all(
            not x["provisional"] for x in c.get(f"/api/traces/{DONE}").json()["causes"])


def test_in_progress_excluded_from_overview_stats_and_baseline():
    with TestClient(app_with([running_trace(), finished()], now_s=12.5)) as c:
        o = c.get("/api/overview").json()
        assert o["requests"] == 1
        stats = {(s["name"], s["count"]) for s in c.get("/api/stats/spans").json()}
        assert ("agent.prepare", 1) in stats and all(n != "span.started" for n, _ in stats)
        assert all(n != "chat qwen" for n, _ in stats)
        b = c.app.state.analyzer
        import asyncio
        base = asyncio.run(b.baseline())
        assert base.traces_scanned == 1
        assert "duration:ai-server:span.started" not in base.records


def test_server_span_with_parent_outside_trace_counts_as_root():
    # 브라우저 span 이 저장소에 없어도, 그 아래 SERVER span 이 도착했으면 끝난 요청이다
    t = tr(sp("POST /api/chat", 0, 5, id="w", parent="browser-span", kind="server", service="demo-spring"),
           sp("POST", 0.1, 4.9, parent="w", kind="client", service="demo-spring"), trace_id=DONE)
    m = materialize(t, now_us=us(5 + 3600), grace_us=GRACE_US)
    assert (m.in_progress, m.incomplete) == (False, False)


def test_rootless_internal_children_still_in_progress():
    # 부모가 밖에 있어도 SERVER 가 아니면(AI 서버 루트가 아직 안 옴) 루트로 보지 않는다
    t = tr(sp("chat qwen", 1, 2, parent="ai-root", kind="client"), trace_id=ORPHAN)
    assert materialize(t, now_us=us(10), grace_us=GRACE_US).in_progress is True


def test_cut_synthesized_span_not_in_baseline_or_stats():
    from tracer.baseline import Baseline

    t = tr(sp("POST /chat", 0, 9, id="run", kind="server"), marker("open-llm", "chat qwen", "llm", 2.5),
           trace_id=RUN)
    m = materialize(t, now_us=us(9 + 601), grace_us=GRACE_US)
    assert m.incomplete is True
    assert "duration:ai-server:chat qwen" not in Baseline.from_traces([m]).records
    with TestClient(app_with([t], now_s=9 + 601)) as c:
        assert all(s["name"] != "chat qwen" for s in c.get("/api/stats/spans").json())


def test_overview_counts_only_user_requests_like_the_list():
    # 서버 기동 때 DB 만들기·페이지 로드·OPTIONS 만 있는 추적은 요청 목록처럼 현황에서도 세지 않는다
    boot = tr(sp("CREATE TABLE demo.users", 0, 0.01, kind="client", service="demo-spring", attrs={"db.system": "h2"}),
              trace_id="4" * 32)
    page = tr(sp("documentLoad", 0, 0.3, service="demo-front"), trace_id="5" * 32)
    pre = tr(sp("OPTIONS", 0, 0.002, kind="server", service="demo-spring", attrs={"http.request.method": "OPTIONS"}),
             trace_id="6" * 32)
    with TestClient(app_with([finished(), boot, page, pre], now_s=12.5)) as c:
        assert len(c.get("/api/traces").json()) == 1
        assert c.get("/api/overview").json()["requests"] == 1
