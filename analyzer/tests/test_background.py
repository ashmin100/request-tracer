"""응답 뒤 작업: 맨 위 구간(응답)이 끝난 뒤에도 이어진 구간을 따로 세고, 요청 시간은 응답까지로 본다."""

from fastapi.testclient import TestClient

from main import create_app
from tests.factory import sp, tr, us
from tests.test_api import FakeStore
from tracer.inflight import materialize

LEARN = "4" * 32
SKEW = "5" * 32
OPEN = "6" * 32
ORPHAN = "7" * 32


def learn_trace(tid=LEARN):
    # 학습 요청: 0.2초 만에 "접수됐다"고 답하고, 색인은 응답 뒤 180초 동안 이어진다
    return tr(
        sp("POST /docsbot/learn", 0, 0.2, id="r", kind="server"),
        sp("parse pdf", 0.05, 0.15, parent="r"),
        sp("BackgroundTask index", 0.2, 180.2, id="bg", parent="r"),
        sp("embed", 1, 170, parent="bg"),
        trace_id=tid,
    )


def skew_trace():
    # 서버 시계 차이로 하위 구간이 루트보다 0.5초 늦게 끝난 것처럼 보인다 → 응답 뒤 작업이 아니다
    return tr(
        sp("POST /api/chat", 0, 10, id="w", service="demo-spring", kind="server"),
        sp("POST /chat", 0.1, 10.5, parent="w", kind="server"),
        trace_id=SKEW,
    )


def test_background_spans_are_those_ending_after_the_response():
    t = learn_trace()
    assert {s.name for s in t.background()} == {"BackgroundTask index", "embed"}
    assert t.response_ms == 200
    assert t.background_ms == 180_000


def test_clock_skew_under_a_second_is_not_background():
    t = skew_trace()
    assert t.background() == []
    assert t.background_ms is None
    assert t.response_ms == t.total_ms == 10_500


def test_no_background_when_root_is_a_child_whose_parent_is_missing():
    # 루트가 아직 안 왔고 가장 이른 구간이 SERVER 도 아니다 → 응답 끝을 알 수 없으니 나누지 않는다
    t = tr(sp("agent.prepare", 0, 1, parent="gone"), sp("chat qwen", 1, 30, parent="gone"), trace_id=ORPHAN)
    assert t.background() == []
    assert t.response_ms == t.total_ms


def running_background_trace():
    # 응답은 끝났고, 응답 뒤 작업의 하위 구간이 아직 열려 있다(표시만 있음)
    return tr(
        sp("POST /docsbot/learn", 0, 0.2, id="r", kind="server"),
        sp("BackgroundTask index", 0.2, 0.2, id="m", parent="r", attrs={
            "app.inflight.span_id": "bg", "app.inflight.name": "BackgroundTask index",
            "app.inflight.kind": "other", "app.inflight.start_us": us(0.2)}).model_copy(update={"name": "span.started"}),
        trace_id=OPEN,
    )


def test_materialized_open_background_keeps_response_done():
    t = materialize(running_background_trace(), now_us=us(60.2), grace_us=600 * 1_000_000)
    assert t.in_progress is True
    assert [s.name for s in t.background()] == ["BackgroundTask index"]
    assert t.response_ms == 200


def make_client(traces, now_s):
    app = create_app(store=FakeStore(traces), web_dir=None)
    app.state.analyzer.clock = lambda: us(now_s) / 1e6
    return TestClient(app)


def test_list_reports_response_time_and_background_separately():
    with make_client([learn_trace(), skew_trace()], 300) as c:
        rows = {r["trace_id"]: r for r in c.get("/api/traces").json()}
    assert rows[LEARN]["total_ms"] == 200
    assert rows[LEARN]["background_ms"] == 180_000 and rows[LEARN]["background_in_progress"] is False
    assert rows[SKEW]["total_ms"] == 10_500 and rows[SKEW]["background_ms"] is None


def test_list_running_background_counts_from_response_end():
    with make_client([running_background_trace()], 60.2) as c:
        [row] = c.get("/api/traces").json()
    assert row["in_progress"] is True and row["background_in_progress"] is True
    assert row["total_ms"] == 200 and row["background_ms"] == 60_000


def test_detail_marks_background_spans():
    with make_client([learn_trace()], 300) as c:
        d = c.get(f"/api/traces/{LEARN}").json()
    assert d["total_ms"] == 200 and d["background_ms"] == 180_000
    marked = {s["name"] for s in d["spans"] if s["background"]}
    assert marked == {"BackgroundTask index", "embed"}


def test_list_min_ms_uses_response_time():
    # 응답 0.2초 + 뒤 작업 3분인 학습 요청은 "1초 넘는 요청"이 아니다
    with make_client([learn_trace(), skew_trace()], 300) as c:
        slow = [r["trace_id"] for r in c.get("/api/traces", params={"min_ms": 1000}).json()]
    assert slow == [SKEW]
