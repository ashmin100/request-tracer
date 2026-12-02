"""조회 모듈 테스트. 고정 파일은 Jaeger 2.23.0 의 /api/v3 실제 응답(호스트 정보만 지운 사본)이다.

Jaeger 2.23.0 은 예전 조회 경로(/api/services, /api/traces)에 404 를 준다. v3 만 쓴다.
"""

import json
import logging
from pathlib import Path

import httpx

from tracer.store import JaegerTraceStore, parse_otlp_traces

FIX = Path(__file__).parent / "fixtures"


def load(name: str) -> dict:
    return json.loads((FIX / name).read_text())


def test_parse_error_trace_tree_kinds_and_messages():
    [t] = parse_otlp_traces(load("jaeger_v3_trace_error.json"))
    assert t.trace_id == "7706f84b71d8a203e72a0256a05108c2"
    root = t.root()
    assert root.name == "POST /api/chat" and root.kind == "server" and root.service == "demo-spring"
    assert root.error is True
    names = [c.name for c in t.children(root.span_id)]
    assert names == ["SELECT demo.demo_user", "POST"]
    db, post = t.children(root.span_id)
    assert db.kind == "client" and db.attrs["db.system"] == "h2" and db.error is False
    assert post.error and post.error_message == "java.net.ConnectException"
    assert post.events[0].name == "exception"
    assert root.attrs["http.response.status_code"] == 502  # intValue 는 문자열로 온다
    assert root.duration_us == 1796174943664277651 // 1000 - 1796174943477261740 // 1000
    assert root.error_message == "502"  # 상태 메시지·예외가 없으면 error.type


def test_parse_status_message_preferred_and_int_attr():
    [t] = parse_otlp_traces(load("jaeger_v3_trace_selftest.json"))
    [s] = t.spans
    assert s.kind == "internal"
    assert s.error_message == "메일 [REDACTED] 로 전송 실패"
    assert s.attrs["app.redacted.count"] == 6


def test_parse_search_groups_spans_by_trace():
    ts = parse_otlp_traces(load("jaeger_v3_search.json"))
    assert len(ts) == 4
    assert sum(len(t.spans) for t in ts) == 5
    assert all(t.spans for t in ts)


def test_parse_skips_broken_span_and_garbage():
    body = load("jaeger_v3_trace_ok.json")
    body["result"]["resourceSpans"][0]["scopeSpans"][0]["spans"].append({"spanId": "x"})
    [t] = parse_otlp_traces(body)
    assert len(t.spans) == 3
    assert parse_otlp_traces({"error": {"httpCode": 404}}) == []
    assert parse_otlp_traces({"result": None}) == []


def test_error_message_truncated_to_500():
    body = load("jaeger_v3_trace_selftest.json")
    body["result"]["resourceSpans"][0]["scopeSpans"][0]["spans"][0]["status"]["message"] = "x" * 900
    [t] = parse_otlp_traces(body)
    assert len(t.spans[0].error_message) == 500


def _store(handler) -> JaegerTraceStore:
    return JaegerTraceStore("http://jaeger", transport=httpx.MockTransport(handler))


async def test_get_returns_trace():
    def handler(req: httpx.Request) -> httpx.Response:
        assert req.url.path == "/api/v3/traces/856bb9c35a0cb6d76a89a8b0f6d1e896"
        return httpx.Response(200, json=load("jaeger_v3_trace_ok.json"))

    t = await _store(handler).get("856bb9c35a0cb6d76a89a8b0f6d1e896")
    assert t is not None and len(t.spans) == 3


async def test_get_not_found_returns_none_without_warning(caplog):
    def handler(req):
        return httpx.Response(404, json=load("jaeger_v3_notfound.json"))

    store = _store(handler)
    with caplog.at_level(logging.WARNING, logger="tracer.store"):
        assert await store.get("0123456789abcdef0123456789abcdef") is None
    assert not caplog.records
    assert store.last_ok is True


async def test_services_excludes_jaeger_itself():
    store = _store(lambda req: httpx.Response(200, json=load("jaeger_v3_services.json")))
    assert await store.services() == ["tracer-selftest", "demo-spring"]


async def test_search_passes_v3_params():
    seen = {}

    def handler(req: httpx.Request) -> httpx.Response:
        assert req.url.path == "/api/v3/traces"
        seen.update(dict(req.url.params))
        return httpx.Response(200, json=load("jaeger_v3_search.json"))

    ts = await _store(handler).search(service="demo-spring", start_us=1_764_640_000_000_000,
                                      end_us=1_764_643_600_000_000, min_duration_us=1_500_000, limit=7)
    assert len(ts) == 4
    assert seen["query.service_name"] == "demo-spring"
    assert seen["query.start_time_min"] == "2025-12-02T01:46:40Z"
    assert seen["query.start_time_max"] == "2025-12-02T02:46:40Z"
    assert seen["query.duration_min"] == "1500000us"
    assert seen["query.search_depth"] == "7"
    assert ts == sorted(ts, key=lambda t: t.start_us, reverse=True)


async def test_search_without_service_queries_each_service_and_merges():
    """서비스 없이 한 번에 찾으면 Jaeger 자기 trace(service=jaeger)가 개수 제한을 다 채운다.
    그래서 서비스마다 따로 찾아 합친다."""
    asked = []

    def handler(req: httpx.Request) -> httpx.Response:
        if req.url.path == "/api/v3/services":
            return httpx.Response(200, json={"services": ["jaeger", "demo-spring", "tracer-selftest"]})
        params = dict(req.url.params)
        asked.append(params.get("query.service_name"))
        assert "query.start_time_min" in params and "query.start_time_max" in params
        # 두 서비스가 같은 trace 를 돌려줘도(서비스를 건너는 trace) 한 번만 센다
        return httpx.Response(200, json=load("jaeger_v3_search.json"))

    ts = await _store(handler).search(limit=3)
    assert sorted(asked) == ["demo-spring", "tracer-selftest"]
    assert len(ts) == 3
    assert len({t.trace_id for t in ts}) == 3
    assert ts == sorted(ts, key=lambda t: t.start_us, reverse=True)
    everything = await _store(handler).search(limit=100)
    assert len(everything) == 4


async def test_search_filters_errors():
    def handler(req):
        if req.url.path == "/api/v3/services":
            return httpx.Response(200, json={"services": ["demo-spring"]})
        return httpx.Response(200, json=load("jaeger_v3_trace_error.json"))

    ts = await _store(handler).search(error_only=True)
    assert [t.trace_id for t in ts] == ["7706f84b71d8a203e72a0256a05108c2"]
    ok = _store(lambda req: httpx.Response(200, json=load("jaeger_v3_trace_ok.json")))
    assert await ok.search(service="demo-spring", error_only=True) == []


async def test_search_no_results_404_is_empty():
    store = _store(lambda req: httpx.Response(404, json=load("jaeger_v3_notfound.json")))
    assert await store.search(service="x") == []


async def test_jaeger_down_returns_empty_and_logs_warning(caplog):
    def handler(req):
        raise httpx.ConnectError("refused")

    store = _store(handler)
    with caplog.at_level(logging.WARNING, logger="tracer.store"):
        assert await store.search(service="ai-server") == []
        assert await store.get("abc") is None
        assert await store.services() == []
    warnings = [r for r in caplog.records if r.levelno == logging.WARNING]
    assert len(warnings) == 3 and all("Jaeger" in r.getMessage() for r in warnings)
    assert store.last_ok is False


async def test_jaeger_bad_json_or_500_returns_empty():
    assert await _store(lambda r: httpx.Response(200, text="<html>")).search(service="x") == []
    assert await _store(lambda r: httpx.Response(500, text="boom")).get("x") is None


async def test_partial_failure_marks_partial_status():
    def handler(req: httpx.Request) -> httpx.Response:
        if req.url.path == "/api/v3/services":
            return httpx.Response(200, json={"services": ["a", "b", "c"]})
        if req.url.params["query.service_name"] == "b":
            raise httpx.ConnectError("b 조회 실패")
        return httpx.Response(200, json=load("jaeger_v3_search.json"))

    store = _store(handler)
    ts = await store.search()
    assert len(ts) == 4  # a·c 결과는 준다
    assert store.status == "partial" and store.last_ok is True
    assert await store.services() == ["a", "b", "c"] and store.status == "ok"


async def test_all_failed_is_down():
    def handler(req):
        if req.url.path == "/api/v3/services":
            return httpx.Response(200, json={"services": ["a", "b"]})
        raise httpx.ConnectError("x")

    store = _store(handler)
    assert await store.search() == []
    assert store.status == "down" and store.last_ok is False
