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


def _otlp(*spans):
    def attr(k, v):
        return {"key": k, "value": {"stringValue": v}}
    raw = [{"traceId": "t1", "spanId": sid, "parentSpanId": parent, "name": name, "kind": kind,
            "startTimeUnixNano": "1000", "endTimeUnixNano": "2000",
            "status": {"code": 2} if err else {}, "attributes": [attr(k, v) for k, v in attrs.items()]}
           for sid, parent, name, kind, err, attrs in spans]
    return {"result": {"resourceSpans": [{"resource": {"attributes": [attr("service.name", "web")]},
                                          "scopeSpans": [{"spans": raw}]}]}}


def test_db_lookup_not_found_is_not_an_error():
    # 키로 찾기·있는지 확인한 결과 404 는 "없음" 이라는 정상 답이다. 그 아래 전송 구간도 같은 404 면 함께 오류가 아니다.
    [t] = parse_otlp_traces(_otlp(
        ("app", "", "save room", 1, False, {}),
        ("es", "app", "get", 3, True, {"db.system.name": "elasticsearch", "db.operation.name": "get",
                                       "http.status_code": "404"}),
        ("http", "es", "GET", 3, True, {"http.request.method": "GET", "http.status_code": "404", "error.type": "404"}),
        ("ex", "app", "indices.exists", 3, True, {"db.system": "opensearch", "db.operation": "indices.exists",
                                                  "http.response.status_code": "404"}),
    ))
    assert [s.error for s in t.spans] == [False] * 4
    assert all(s.error_message is None for s in t.spans)


def test_other_404_and_lookup_failures_stay_errors():
    [t] = parse_otlp_traces(_otlp(
        ("search", "", "search", 3, True, {"db.system.name": "elasticsearch", "db.operation.name": "search",
                                           "http.status_code": "404"}),
        ("get500", "", "get", 3, True, {"db.system.name": "elasticsearch", "db.operation.name": "get",
                                        "http.status_code": "500"}),
        ("file", "", "file.fetch_text", 3, True, {"http.request.method": "GET", "http.status_code": "404"}),
        ("http", "get500", "GET", 3, True, {"http.request.method": "GET", "http.status_code": "404"}),
    ))
    assert [s.error for s in t.spans] == [True] * 4


def test_lookup_404_cleared_even_if_db_span_not_marked_and_real_misses_kept():
    [t] = parse_otlp_traces(_otlp(
        # 클라이언트에 따라 DB 구간은 오류 표시 없이 끝나고, 아래 HTTP 구간만 404 오류일 수 있다
        ("es", "", "get", 3, False, {"db.system.name": "elasticsearch", "db.operation.name": "get",
                                     "http.response.status_code": 404}),
        ("http", "es", "GET", 3, True, {"http.request.method": "GET", "http.status_code": 404}),
        # 인덱스가 없음은 실제 오류다
        ("noidx", "", "get", 3, True, {"db.system.name": "elasticsearch", "db.operation.name": "get",
                                       "http.status_code": "404", "error.type": "index_not_found_exception"}),
        ("idxget", "", "indices.get", 3, True, {"db.system.name": "elasticsearch",
                                                "db.operation.name": "indices.get", "http.status_code": "404"}),
    ))
    assert {s.span_id: s.error for s in t.spans} == {"es": False, "http": False, "noidx": True, "idxget": True}


def _two_resources(browser_spans, server_spans, browser_lang="webjs"):
    def attr(k, v):
        return {"key": k, "value": {"stringValue": v}}

    def raw(sid, parent, name, kind, start_ms, end_ms):
        return {"traceId": "t1", "spanId": sid, "parentSpanId": parent, "name": name, "kind": kind,
                "startTimeUnixNano": str(start_ms * 1_000_000), "endTimeUnixNano": str(end_ms * 1_000_000),
                "events": [{"name": "mark", "timeUnixNano": str(start_ms * 1_000_000)}]}

    def res(name, lang, spans):
        attrs = [attr("service.name", name)] + ([attr("telemetry.sdk.language", lang)] if lang else [])
        return {"resource": {"attributes": attrs}, "scopeSpans": [{"spans": [raw(*s) for s in spans]}]}

    return {"result": {"resourceSpans": [res("front", browser_lang, browser_spans), res("web", "java", server_spans)]}}


def test_browser_clock_moved_so_server_span_sits_inside_browser_call():
    # PC 시계가 서버보다 늦어 서버 처리 구간(10142-11000ms)이 브라우저 호출 구간(9000-10114ms) 밖으로 나간 경우
    [t] = parse_otlp_traces(_two_resources(
        [("root", "", "chat.submit", 1, 8990, 10300), ("call", "root", "POST", 3, 9000, 10114)],
        [("srv", "call", "POST /api/chat", 2, 10142, 11000), ("ai", "srv", "POST", 3, 10150, 10990)],
    ))
    s = {x.span_id: x for x in t.spans}
    assert (s["srv"].start_us, s["ai"].start_us) == (10_142_000, 10_150_000)  # 서버 구간은 그대로
    assert s["call"].start_us <= s["srv"].start_us and s["srv"].end_us <= s["call"].end_us
    assert s["call"].start_us - 9_000_000 == s["root"].start_us - 8_990_000  # 브라우저 구간은 같은 양만큼
    assert s["call"].events[0].ts_us == s["call"].start_us
    assert s["call"].attrs["app.clock_shift_ms"] == s["root"].attrs["app.clock_shift_ms"] == 1014.0


def test_clock_not_moved_when_inside_or_not_browser():
    inside = _two_resources([("call", "", "POST", 3, 9000, 12000)], [("srv", "call", "POST /x", 2, 9500, 11000)])
    other = _two_resources([("call", "", "POST", 3, 9000, 10000)], [("srv", "call", "POST /x", 2, 10500, 11000)],
                           browser_lang="python")
    for body in (inside, other):
        [t] = parse_otlp_traces(body)
        assert [x.start_us for x in t.spans] == sorted(x.start_us for x in t.spans)
        assert all("app.clock_shift_ms" not in x.attrs for x in t.spans)
    [t] = parse_otlp_traces(other)
    assert t.spans[0].start_us == 9_000_000
