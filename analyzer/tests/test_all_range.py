"""화면의 「전체 기간」(from=1). 시작을 가장 이른 요청으로 당기고, 직전 같은 길이 기간은 읽지 않는다."""
from fastapi.testclient import TestClient

from main import create_app
from tests.factory import us
from tests.test_api import ERR, FakeStore, error_trace, slow_trace

NOW = us(10 * 86400)


def _client(store, tmp_path):
    return TestClient(create_app(store=store, web_dir=tmp_path / "none"))


def test_overview_all_range_skips_previous_period(tmp_path):
    store = FakeStore([slow_trace(), error_trace()])
    with _client(store, tmp_path) as c:
        o = c.get("/api/overview", params={"from": 1, "to": NOW}).json()
    assert o["requests"] == 2 and o["p90_prev_ms"] is None
    assert all(call["start_us"] >= 1 for call in store.calls)


def test_security_report_all_range_starts_at_first_request(tmp_path):
    store = FakeStore([slow_trace(), error_trace()])
    with _client(store, tmp_path) as c:
        r = c.get("/api/security/report", params={"from": 1, "to": NOW}).json()
    starts = r["trend"]["starts"]
    assert starts and starts[0] == us(0) and len(starts) <= 11
    assert all(call["start_us"] >= 1 for call in store.calls)


def test_security_report_all_range_without_requests_has_no_bars(tmp_path):
    with _client(FakeStore([]), tmp_path) as c:
        r = c.get("/api/security/report", params={"from": 1, "to": NOW}).json()
    assert r["trend"]["starts"] == []


def test_metrics_llm_all_range_starts_at_first_request(tmp_path):
    with _client(FakeStore([slow_trace(), error_trace()]), tmp_path) as c:
        pts = c.get("/api/metrics/llm", params={"from": 1, "to": us(200)}).json()
    assert pts and pts[0]["ts_us"] >= us(0) - 2_000_000


def test_errors_all_range_spreads_sparkline_from_first_request(tmp_path):
    with _client(FakeStore([slow_trace(), error_trace(t0=100.0), error_trace(tid="f" * 32, t0=5000.0, p="e2")]), tmp_path) as c:
        groups = c.get("/api/errors", params={"from": 1, "to": us(5010)}).json()
    g = next(g for g in groups if g["count"] >= 2)
    assert sum(1 for v in g["buckets"] if v) >= 2  # 두 오류가 마지막 한 칸에 몰리지 않는다
