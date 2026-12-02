"""구간 상세의 "구간 시간 분포": 같은 이름 구간의 시간 분포(/api/stats/spans/distribution)."""

from tests.factory import sp, tr
from tests.test_baseline_options import MIN_US, TGT, at, client_for, hexid, now_us, req  # noqa: F401

URL = "/api/stats/spans/distribution"


def test_group_by_route_from_trace_and_exclude_that_trace(now_us):
    traces = [req("target", "POST /api/chat", 1.2, now_us)]
    traces += [req(f"a{i}", "POST /api/chat", 1.0 + i * 0.1, now_us - (i + 1) * MIN_US) for i in range(3)]
    traces += [req(f"b{i}", "POST /api/other", 0.3, now_us - (i + 1) * MIN_US) for i in range(2)]
    with client_for(traces) as c:
        d = c.get(URL, params={"name": "es.search", "trace_id": TGT, "baseline_group": "route"}).json()
        assert d["name"] == "es.search" and d["count"] == 3  # 같은 경로 3건, 보고 있는 요청은 뺀다
        assert (d["min_ms"], d["p50_ms"], d["max_ms"]) == (1000.0, 1100.0, 1200.0)
        assert d["basis"] == "최근 7일 · 같은 경로 · 3건" and d["note"] is None
        d = c.get(URL, params={"name": "es.search", "trace_id": TGT}).json()
        assert d["count"] == 5 and d["basis"] == "최근 7일 · 5건"
        assert c.get(URL, params={"name": "es.search", "trace_id": "0" * 32}).status_code == 404


def test_excludes_errors_4xx_in_progress_and_cancelled(now_us):
    def one(tid, **kw):
        return at(tr(sp("POST /chat", 0, 5, id=f"{tid}-r", kind="server"),
                     sp("es.write", 1, 2, parent=f"{tid}-r", **kw), trace_id=hexid(tid)), now_us - MIN_US)

    traces = [one("ok1"), one("ok2"), one("err", error=True), one("http4", attrs={"http.response.status_code": 404})]
    traces.append(one("cancel", attrs={"app.request.cancelled": True}))
    traces.append(at(tr(sp("es.write", 1, 2, parent="missing-root"), trace_id=hexid("running")), now_us))
    with client_for(traces) as c:
        d = c.get(URL, params={"name": "es.write"}).json()
        assert d["count"] == 2


def test_log_bins_when_spread_is_wide(now_us):
    secs = [0.01, 0.02, 0.05, 0.1, 0.3, 1.0]  # 최댓값/최솟값 100배
    traces = [req(f"x{i}", "POST /api/chat", s, now_us - i * MIN_US) for i, s in enumerate(secs)]
    with client_for(traces) as c:
        d = c.get(URL, params={"name": "es.search"}).json()
    bins = d["bins"]
    assert len(bins) == 20 and sum(b["n"] for b in bins) == 6
    assert bins[0]["lo_ms"] == 10.0 and bins[-1]["hi_ms"] == 1000.0
    assert bins[0]["hi_ms"] == 12.6  # 10 * 100^(1/20)
    assert bins[0]["n"] == 1 and bins[-1]["n"] == 1


def test_linear_bins_when_spread_is_narrow(now_us):
    secs = [0.1, 0.15, 0.2, 0.3]
    traces = [req(f"y{i}", "POST /api/chat", s, now_us - i * MIN_US) for i, s in enumerate(secs)]
    with client_for(traces) as c:
        d = c.get(URL, params={"name": "es.search"}).json()
    bins = d["bins"]
    assert len(bins) == 20 and [b["lo_ms"] for b in bins[:3]] == [100.0, 110.0, 120.0]
    assert bins[-1]["hi_ms"] == 300.0 and sum(b["n"] for b in bins) == 4
    assert bins[5]["n"] == 1 and bins[10]["n"] == 1 and bins[-1]["n"] == 1


def test_empty(now_us):
    with client_for([req("z", "POST /api/chat", 0.1, now_us)]) as c:
        d = c.get(URL, params={"name": "no.such.span"}).json()
    assert d["count"] == 0 and d["bins"] == [] and d["note"] == "비교할 기록이 없습니다"
    assert d["p50_ms"] is None and d["min_ms"] is None
