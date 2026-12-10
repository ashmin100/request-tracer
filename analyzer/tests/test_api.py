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
        self.get_calls: list[str] = []

    async def get(self, trace_id):
        self.get_calls.append(trace_id)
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


SLOW = "5106" + "0" * 28
ERR = "e" * 32


def slow_trace(tid=SLOW, t0=0.0, p="slow"):
    return tr(
        sp("POST /api/chat", t0, t0 + 64, id=f"{p}-w", service="demo-spring", kind="server"),
        sp("POST", t0 + 0.1, t0 + 63.9, id=f"{p}-wc", parent=f"{p}-w", service="demo-spring", kind="client",
           attrs={"http.request.method": "POST"}),
        sp("POST /chat", t0 + 0.2, t0 + 63.8, id=f"{p}-r", parent=f"{p}-wc", kind="server",
           attrs={"app.chatroom.id": "room-7"}),
        sp("agent.run", t0 + 0.3, t0 + 63.7, id=f"{p}-run", parent=f"{p}-r"),
        llm(t0 + 1, t0 + 6, parent=f"{p}-run", inp=8104, out=96, ft=t0 + 1.3,
            attrs={"gen_ai.provider.name": "vllm", "app.request.chars": 900}, id=f"{p}-l1"),
        llm(t0 + 42, t0 + 61.2, parent=f"{p}-run", inp=3520, out=1412, ft=t0 + 43.1,
            attrs={"gen_ai.provider.name": "vllm"}, id=f"{p}-l2"),
        sp("stream.hold", t0 + 61.2, t0 + 63.5, id=f"{p}-hold", parent=f"{p}-run"),
        sp("stream.send", t0 + 63.5, t0 + 63.6, parent=f"{p}-run", events=[ev("stream.first_chunk_to_user", t0 + 63.5)]),
        trace_id=tid,
    )


def error_trace(tid=ERR, t0=100.0, p="err"):
    return tr(
        sp("POST /chat", t0, t0 + 3, id=f"{p}-r", kind="server", error=True, msg="500"),
        llm(t0 + 1, t0 + 2, parent=f"{p}-r", out=None, id=f"{p}-l", error=True,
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
    r = client.get("/api/traces", params={"from": 1, "to": 2, "min_ms": 1000, "service": "ai-server", "limit": 10})
    assert r.status_code == 200 and r.headers["x-jaeger-status"] == "ok"
    rows = {x["trace_id"]: x for x in r.json()}
    [call] = [c for c in store.calls if c["min_duration_us"]]
    assert call["start_us"] == 1 and call["end_us"] == 2 and call["min_duration_us"] == 1_000_000
    assert call["service"] == "ai-server" and call["limit"] == 30
    row = rows[SLOW]
    assert row["root_name"] == "POST /api/chat" and row["service"] == "demo-spring"
    assert row["total_ms"] == 64000.0
    assert row["tokens_in"] == 8104 + 3520 and row["tokens_out"] == 96 + 1412
    assert row["error"] is False and "R5" in row["causes"]
    assert row["model"] == "qwen" and row["services"] == ["demo-spring", "ai-server"]
    assert rows[ERR]["error"] is True


def test_trace_list_search_by_chatroom_or_trace_id(client):
    assert [x["trace_id"] for x in client.get("/api/traces", params={"q": "room-7"}).json()] == [SLOW]
    assert [x["trace_id"] for x in client.get("/api/traces", params={"q": ERR[:4]}).json()] == [ERR]
    assert client.get("/api/traces", params={"error": True}).json()[0]["trace_id"] == ERR


def test_trace_list_search_reaches_past_limit(client, store):
    # 검색은 limit 으로 자르기 전에 걸러야 기간 안의 오래된 요청도 찾는다(SLOW 가 ERR 보다 오래됨)
    assert [x["trace_id"] for x in client.get("/api/traces", params={"q": "room-7", "limit": 1}).json()] == [SLOW]
    assert store.calls[0]["limit"] == 1000  # 목록 조회(뒤의 평소 값 조회가 아니라)


def test_trace_detail(client):
    body = client.get(f"/api/traces/{SLOW}").json()
    assert body["trace_id"] == SLOW and body["total_ms"] == 64000.0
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
    t = store.traces[SLOW]
    t.spans.append(sp("POST /chat http send", 63.5, 63.6, id="slow-asgi", parent="slow-r", trace_id=SLOW))
    names = [s["name"] for s in client.get(f"/api/traces/{SLOW}").json()["spans"]]
    assert "POST /chat http send" not in names
    raw = [s["name"] for s in client.get(f"/api/traces/{SLOW}", params={"raw": 1}).json()["spans"]]
    assert "POST /chat http send" in raw


def test_invalid_trace_id_is_404_without_store_call(store, client):
    for bad in ["nope", ERR.upper(), SLOW + "0", "..%2F..%2Fapi%2Fservices"]:
        r = client.get(f"/api/traces/{bad}")
        assert r.status_code == 404, bad
        assert client.get(f"/api/traces/{bad}/causes").status_code == 404
    assert store.get_calls == []
    assert client.get("/api/traces/nope").json()["detail"]["status"] == "not_found"


def test_trace_detail_not_found_and_causes(client):
    r = client.get("/api/traces/nope")
    assert r.status_code == 404 and r.json()["detail"]["status"] == "not_found"
    causes = client.get(f"/api/traces/{SLOW}/causes").json()
    assert {"span_id", "rule_id", "severity", "message", "evidence"} <= set(causes[0])
    assert client.get("/api/traces/nope/causes").status_code == 404


def test_errors(client):
    [g] = client.get("/api/errors").json()
    assert g["fingerprint"] == "context length <N> > <N>" and g["rule_id"] == "R9"
    assert g["chain"][0].startswith("chat qwen")
    assert client.get("/api/errors", params={"swallowed": True}).json() == []
    assert g["handling"] == "failed" and g["span_kind"] == "llm"


def test_security(client):
    s = client.get("/api/security/egress").json()
    assert s["external_calls"] == 1 and s["internal_only_ratio"] == 0.5
    assert {e["target"] for e in s["egress"]} == {"openai", "vllm"}


def test_service_map(client):
    m = client.get("/api/service-map").json()
    assert {"demo-spring", "ai-server", "vllm", "openai"} <= {n["name"] for n in m["nodes"]}
    assert any(e["source"] == "demo-spring" and e["target"] == "ai-server" for e in m["edges"])
    ai = next(n for n in m["nodes"] if n["name"] == "ai-server")
    assert {r["route"] for r in ai["routes"]} == {"POST /chat"} and ai["security"]["requests"] == 2
    assert m["flow"]["route"] == "POST /api/chat" and m["flow"]["trace_id"] == SLOW
    only = client.get("/api/service-map", params={"route": "POST /api/chat"}).json()
    assert "openai" not in {n["name"] for n in only["nodes"]} and "vllm" in {n["name"] for n in only["nodes"]}


def test_service_map_marks_when_search_limit_was_reached(store, client, monkeypatch):
    import tracer.api as api_mod
    n = len(store.traces)
    monkeypatch.setattr(api_mod, "MAP_LIMIT", n)
    m = client.get("/api/service-map").json()
    assert m["limited"] is False and m["limit"] == n  # 딱 한도만큼이면 빠진 요청이 없다
    monkeypatch.setattr(api_mod, "MAP_LIMIT", n - 1)
    assert client.get("/api/service-map").json()["limited"] is True


def test_compare(client):
    rows = client.post("/api/compare", json={"trace_ids": [SLOW, ERR, "0" * 32, "../x"]}).json()
    assert [r["trace_id"] for r in rows] == [SLOW, ERR]
    assert rows[0]["segments"]["답 붙잡기"] == 2300.0


def test_stats_spans(client):
    stats = client.get("/api/stats/spans", params={"name": "chat"}).json()
    [s] = [x for x in stats if x["name"] == "chat qwen"]
    assert s["count"] == 3 and s["p50_ms"] == 5000.0 and s["model"] == "qwen"
    assert s["error_ratio"] == round(1 / 3, 4)


def test_stats_spans_hide_asgi_internal_unless_raw(store, client):
    store.traces[SLOW].spans.append(sp("POST /chat http send", 63.5, 63.5, id="slow-asgi", parent="slow-r",
                                         trace_id=SLOW))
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
    assert rows["ai-server"]["requests"] == 2 and rows["ai-server"]["error_rate"] == 0.5
    assert o["error_groups"] == 1 and o["jaeger"] is True
    assert o["p50_ms"] == 33500.0 and o["error_ratio"] == 0.5
    assert o["p90_prev_ms"] == o["p90_ms"]  # 가짜 저장소는 기간을 무시하므로 이전 기간도 같은 값


def test_static_web_served(client):
    r = client.get("/")
    assert r.status_code == 200 and "요청 추적기" in r.text


def test_partial_jaeger_result_is_marked_and_not_cached_as_baseline(tmp_path):
    store = FakeStore([slow_trace(), error_trace()])
    store.status = "partial"
    with TestClient(create_app(store=store, web_dir=tmp_path / "none")) as c:
        r = c.get("/api/traces", params={"limit": 50})
        assert r.status_code == 200 and r.headers["x-jaeger-status"] == "partial"
        c.get("/api/traces", params={"limit": 50})
        baseline_calls = [x for x in store.calls if x["limit"] == 300]
        assert len(baseline_calls) == 2  # 부분 결과는 평소 값 캐시에 넣지 않는다
        store.status = "ok"
        c.get("/api/traces", params={"limit": 50})
        c.get("/api/traces", params={"limit": 50})
        assert len([x for x in store.calls if x["limit"] == 300]) == 3


def test_jaeger_down_gives_empty_not_500(tmp_path):
    down = FakeStore([slow_trace()], up=False)
    with TestClient(create_app(store=down, web_dir=tmp_path / "none")) as c:
        r = c.get("/api/traces")
        assert r.status_code == 200 and r.json() == [] and r.headers["x-jaeger-status"] == "down"
        d = c.get(f"/api/traces/{SLOW}")
        assert d.status_code == 404 and d.json()["detail"]["status"] == "jaeger_down"
        for path in ["/api/errors", "/api/metrics/llm", "/api/stats/spans"]:
            assert c.get(path).json() == []
        assert c.get("/api/security/egress").json()["external_calls"] == 0
        assert c.get("/api/service-map").json() == {"nodes": [], "edges": [], "flow": None, "limited": False, "limit": 500,
                                                       "compare": {"versions": False, "prev": False}}
        ov = c.get("/api/overview").json()
        assert ov["requests"] == 0 and ov["p50_ms"] is None and ov["p90_prev_ms"] is None
        assert c.get("/healthz").json()["jaeger"] is False
        assert c.get("/").status_code == 404


def test_web_dir_default_points_to_repo_web():
    from main import DEFAULT_WEB_DIR

    assert DEFAULT_WEB_DIR == Path(__file__).resolve().parents[2] / "web"


def test_kind_group_image_extract():
    from tracer.api import kind_group

    assert kind_group(sp("image.extract", 0, 1)) == "image"
    assert kind_group(sp("parse pptx", 0, 1)) == "parse"


def test_trace_list_hides_traces_without_incoming_request(store, client):
    # 서버 기동 때 DB 만들기·브라우저 페이지 로드처럼 들어온 요청(server 구간)이 없는 추적은 목록에 쌓이지 않게 뺀다
    boot = tr(sp("INSERT demo.system_preferences", 200, 200.01, service="demo-spring", kind="client",
                 attrs={"db.system": "h2"}), trace_id="b" * 32)
    page = tr(sp("documentLoad", 201, 201.5, service="demo-front"), trace_id="d" * 32)
    cut = tr(sp("llm", 202, 203, parent="gone"), trace_id="c" * 32)  # 루트가 아직 없거나 끊긴 요청

    for t in (boot, page, cut):
        store.traces[t.trace_id] = t
    ids = [x["trace_id"] for x in client.get("/api/traces", params={"limit": 2}).json()]
    assert "b" * 32 not in ids and "d" * 32 not in ids
    assert ids == ["c" * 32, ERR]  # 루트 없는 요청은 남기고, 뺀 만큼 더 읽어 limit 을 채운다


def test_trace_list_hides_cors_preflight(store, client):
    # 브라우저가 다른 주소의 서버를 부르기 전에 묻는 사전 확인(OPTIONS)은 사용자가 한 요청이 아니다
    pre = tr(sp("OPTIONS /api/chat-agent/stream", 300, 300.001, service="demo-spring", kind="server",
                attrs={"http.request.method": "OPTIONS"}), trace_id="f" * 32)
    store.traces[pre.trace_id] = pre
    assert "f" * 32 not in [x["trace_id"] for x in client.get("/api/traces").json()]
