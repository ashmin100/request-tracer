from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from main import create_app
from tests.factory import ev, llm, sp, tr, us
from tracer.model import Trace


class FakeStore:
    def __init__(self, traces: list[Trace], up: bool = True):
        self.traces = {t.trace_id: t for t in traces}
        self.up = up
        self.last_ok = up
        self.calls: list[dict] = []

    async def get(self, trace_id):
        return self.traces.get(trace_id) if self.up else None

    async def search(self, service=None, start_us=None, end_us=None, min_duration_us=None, error_only=False, limit=100):
        self.calls.append(dict(service=service, start_us=start_us, end_us=end_us, min_duration_us=min_duration_us,
                               error_only=error_only, limit=limit))
        if not self.up:
            return []
        out = [t for t in self.traces.values()
               if (not service or any(s.service == service for s in t.spans))
               and (not min_duration_us or t.total_ms * 1000 >= min_duration_us)
               and (not error_only or any(s.error for s in t.spans))]
        return sorted(out, key=lambda t: t.start_us, reverse=True)[:limit]

    async def services(self):
        return sorted({s.service for t in self.traces.values() for s in t.spans}) if self.up else []


def slow_trace(tid="slow", t0=0.0):
    return tr(
        sp("POST /api/chat", t0, t0 + 64, id=f"{tid}-w", service="demo-spring", kind="server"),
        sp("POST", t0 + 0.1, t0 + 63.9, id=f"{tid}-wc", parent=f"{tid}-w", service="demo-spring", kind="client",
           attrs={"http.request.method": "POST"}),
        sp("POST /chat", t0 + 0.2, t0 + 63.8, id=f"{tid}-r", parent=f"{tid}-wc", kind="server",
           attrs={"app.chatroom.id": "room-7"}),
        sp("agent.run", t0 + 0.3, t0 + 63.7, id=f"{tid}-run", parent=f"{tid}-r"),
        llm(t0 + 1, t0 + 6, parent=f"{tid}-run", inp=8104, out=96, ft=t0 + 1.3,
            attrs={"gen_ai.provider.name": "vllm", "app.request.chars": 900}, id=f"{tid}-l1"),
        llm(t0 + 42, t0 + 61.2, parent=f"{tid}-run", inp=3520, out=1412, ft=t0 + 43.1,
            attrs={"gen_ai.provider.name": "vllm"}, id=f"{tid}-l2"),
        sp("stream.hold", t0 + 61.2, t0 + 63.5, id=f"{tid}-hold", parent=f"{tid}-run"),
        sp("stream.send", t0 + 63.5, t0 + 63.6, parent=f"{tid}-run", events=[ev("stream.first_chunk_to_user", t0 + 63.5)]),
        trace_id=tid,
    )


def error_trace(tid="err", t0=100.0):
    return tr(
        sp("POST /chat", t0, t0 + 3, id=f"{tid}-r", kind="server", error=True, msg="500"),
        llm(t0 + 1, t0 + 2, parent=f"{tid}-r", out=None, id=f"{tid}-l", error=True,
            msg="context length 140213 > 131072", attrs={"gen_ai.provider.name": "openai", "app.request.chars": 5000}),
        trace_id=tid,
    )


@pytest.fixture
def store():
    return FakeStore([slow_trace(), error_trace()])


@pytest.fixture
def client(store, tmp_path):
    web = tmp_path / "web"
    web.mkdir()
    (web / "index.html").write_text("<!doctype html><title>요청 추적기</title>")
    with TestClient(create_app(store=store, web_dir=web)) as c:
        yield c


def test_healthz(client):
    body = client.get("/healthz").json()
    assert body == {"status": "ok", "jaeger": True, "metrics_source": "trace_estimate"}


def test_trace_list_rows(client, store):
    r = client.get("/api/traces", params={"from": 1, "to": 2, "min_ms": 1000, "service": "aichatter", "limit": 10})
    assert r.status_code == 200 and r.headers["x-jaeger-status"] == "ok"
    rows = {x["trace_id"]: x for x in r.json()}
    [call] = [c for c in store.calls if c["min_duration_us"]]
    assert call["start_us"] == 1 and call["end_us"] == 2 and call["min_duration_us"] == 1_000_000
    assert call["service"] == "aichatter" and call["limit"] == 10
    row = rows["slow"]
    assert row["root_name"] == "POST /api/chat" and row["service"] == "demo-spring"
    assert row["total_ms"] == 64000.0
    assert row["tokens_in"] == 8104 + 3520 and row["tokens_out"] == 96 + 1412
    assert row["error"] is False and "R5" in row["causes"]
    assert row["model"] == "qwen" and row["services"] == ["demo-spring", "aichatter"]
    assert rows["err"]["error"] is True


def test_trace_list_search_by_chatroom_or_trace_id(client):
    assert [x["trace_id"] for x in client.get("/api/traces", params={"q": "room-7"}).json()] == ["slow"]
    assert [x["trace_id"] for x in client.get("/api/traces", params={"q": "er"}).json()] == ["err"]
    assert client.get("/api/traces", params={"error": True}).json()[0]["trace_id"] == "err"


def test_trace_detail(client):
    body = client.get("/api/traces/slow").json()
    assert body["trace_id"] == "slow" and body["total_ms"] == 64000.0
    spans = body["spans"]
    assert spans[0]["name"] == "POST /api/chat" and spans[0]["depth"] == 0
    l2 = next(s for s in spans if s["span_id"] == "slow-l2")
    assert l2["kind_group"] == "llm" and l2["layer"] == "main" and l2["depth"] == 4
    assert l2["ttft_ms"] == pytest.approx(1100, abs=1) and l2["tokens_out"] == 1412
    assert l2["offset_ms"] == 42000.0
    assert next(s for s in spans if s["name"] == "stream.hold")["kind_group"] == "hold"
    assert any(c["rule_id"] == "R5" and c["span_id"] == "slow-hold" for c in body["causes"])
    assert body["metrics_source"] == "trace_estimate" and body["metrics"]


def test_trace_detail_hides_asgi_internal_spans_unless_raw(store, client):
    t = store.traces["slow"]
    t.spans.append(sp("POST /chat http send", 63.5, 63.6, id="slow-asgi", parent="slow-r", trace_id="slow"))
    names = [s["name"] for s in client.get("/api/traces/slow").json()["spans"]]
    assert "POST /chat http send" not in names
    raw = [s["name"] for s in client.get("/api/traces/slow", params={"raw": 1}).json()["spans"]]
    assert "POST /chat http send" in raw


def test_trace_detail_not_found_and_causes(client):
    r = client.get("/api/traces/nope")
    assert r.status_code == 404 and r.json()["detail"]["status"] == "not_found"
    causes = client.get("/api/traces/slow/causes").json()
    assert {"span_id", "rule_id", "severity", "message", "evidence"} <= set(causes[0])
    assert client.get("/api/traces/nope/causes").status_code == 404


def test_errors(client):
    [g] = client.get("/api/errors").json()
    assert g["fingerprint"] == "context length <N> > <N>" and g["rule_id"] == "R9"
    assert g["chain"][0].startswith("chat qwen")
    assert client.get("/api/errors", params={"swallowed": True}).json() == []


def test_security(client):
    s = client.get("/api/security/egress").json()
    assert s["external_calls"] == 1 and s["internal_only_ratio"] == 0.5
    assert {e["target"] for e in s["egress"]} == {"openai", "vllm"}


def test_service_map(client):
    m = client.get("/api/service-map").json()
    assert {"demo-spring", "aichatter", "vllm", "openai"} <= {n["name"] for n in m["nodes"]}
    assert any(e["source"] == "demo-spring" and e["target"] == "aichatter" for e in m["edges"])


def test_compare(client):
    rows = client.post("/api/compare", json={"trace_ids": ["slow", "err", "missing"]}).json()
    assert [r["trace_id"] for r in rows] == ["slow", "err"]
    assert rows[0]["segments"]["답 붙잡기"] == 2300.0


def test_stats_spans(client):
    stats = client.get("/api/stats/spans", params={"name": "chat"}).json()
    [s] = [x for x in stats if x["name"] == "chat qwen"]
    assert s["count"] == 3 and s["p50_ms"] == 5000.0 and s["model"] == "qwen"
    assert s["error_ratio"] == round(1 / 3, 4)


def test_stats_spans_hide_asgi_internal_unless_raw(store, client):
    store.traces["slow"].spans.append(sp("POST /chat http send", 63.5, 63.5, id="slow-asgi", parent="slow-r",
                                         trace_id="slow"))
    names = {x["name"] for x in client.get("/api/stats/spans").json()}
    assert "POST /chat http send" not in names and "chat qwen" in names
    raw = {x["name"] for x in client.get("/api/stats/spans", params={"raw": 1}).json()}
    assert "POST /chat http send" in raw


def test_metrics_llm(client):
    pts = client.get("/api/metrics/llm", params={"from": us(0), "to": us(70)}).json()
    assert pts and all(p["source"] == "trace_estimate" for p in pts)
    assert max(p["running"] for p in pts) >= 1


def test_overview(client):
    o = client.get("/api/overview").json()
    assert o["requests"] == 2 and o["error_requests"] == 1
    assert o["cause_ratio"] == 1.0 and o["rule_counts"]["R5"] == 1
    rows = {r["name"]: r for r in o["services"]}
    assert rows["aichatter"]["requests"] == 2 and rows["aichatter"]["error_rate"] == 0.5
    assert o["error_groups"] == 1 and o["jaeger"] is True
    assert o["p50_ms"] == 33500.0 and o["error_ratio"] == 0.5
    assert o["p90_prev_ms"] == o["p90_ms"]  # 가짜 저장소는 기간을 무시하므로 이전 기간도 같은 값


def test_static_web_served(client):
    r = client.get("/")
    assert r.status_code == 200 and "요청 추적기" in r.text


def test_jaeger_down_gives_empty_not_500(tmp_path):
    down = FakeStore([slow_trace()], up=False)
    with TestClient(create_app(store=down, web_dir=tmp_path / "none")) as c:
        r = c.get("/api/traces")
        assert r.status_code == 200 and r.json() == [] and r.headers["x-jaeger-status"] == "down"
        d = c.get("/api/traces/slow")
        assert d.status_code == 404 and d.json()["detail"]["status"] == "jaeger_down"
        for path in ["/api/errors", "/api/metrics/llm", "/api/stats/spans"]:
            assert c.get(path).json() == []
        assert c.get("/api/security/egress").json()["external_calls"] == 0
        assert c.get("/api/service-map").json() == {"nodes": [], "edges": []}
        ov = c.get("/api/overview").json()
        assert ov["requests"] == 0 and ov["p50_ms"] is None and ov["p90_prev_ms"] is None
        assert c.get("/healthz").json()["jaeger"] is False
        assert c.get("/").status_code == 404


def test_web_dir_default_points_to_repo_web():
    from main import DEFAULT_WEB_DIR

    assert DEFAULT_WEB_DIR == Path(__file__).resolve().parents[2] / "web"
