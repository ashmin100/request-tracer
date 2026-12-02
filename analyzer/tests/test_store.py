import json
import logging
from pathlib import Path

import httpx
import pytest

from tracer.store import JaegerTraceStore, parse_jaeger_trace

FIX = Path(__file__).parent / "fixtures"


def load(name: str) -> dict:
    return json.loads((FIX / name).read_text())


def test_parse_handmade_trace_builds_tree_and_attrs():
    raw = load("jaeger_trace_handmade.json")["data"][0]
    t = parse_jaeger_trace(raw)
    assert t.trace_id == "4bf92f3577b34da6a3ce929d0e0e4736"
    root = t.root()
    assert root is not None and root.name == "POST /api/chat"
    assert root.service == "demo-spring" and root.kind == "server"
    [llm] = t.children(root.span_id)
    assert llm.service == "aichatter"
    assert llm.parent_id == root.span_id
    assert llm.attrs["gen_ai.usage.input_tokens"] == 8104
    assert llm.attrs["app.llm.ttft_ms"] == 300.5
    assert llm.error is True
    assert llm.error_message == "context length 140213 > 131072"
    assert [e.name for e in llm.events] == ["first_token", "exception"]
    assert llm.events[0].ts_us == 1764640001300000
    assert llm.events[1].attrs["exception.type"] == "BadRequestError"
    assert t.by_name("chat ") == [llm]


def test_parse_skips_span_with_missing_fields():
    raw = load("jaeger_trace_handmade.json")["data"][0]
    raw["spans"].append({"spanID": "broken"})
    t = parse_jaeger_trace(raw)
    assert len(t.spans) == 2


def test_error_message_truncated_to_500():
    raw = load("jaeger_trace_handmade.json")["data"][0]
    raw["spans"][1]["tags"][-1]["value"] = "x" * 900
    raw["spans"][1]["logs"] = []
    t = parse_jaeger_trace(raw)
    assert len(t.by_name("chat")[0].error_message) == 500


def _store(handler) -> JaegerTraceStore:
    return JaegerTraceStore("http://jaeger", transport=httpx.MockTransport(handler))


async def test_get_returns_trace():
    body = load("jaeger_trace_handmade.json")

    def handler(req: httpx.Request) -> httpx.Response:
        assert req.url.path == "/api/traces/4bf92f3577b34da6a3ce929d0e0e4736"
        return httpx.Response(200, json=body)

    t = await _store(handler).get("4bf92f3577b34da6a3ce929d0e0e4736")
    assert t is not None and len(t.spans) == 2


async def test_get_not_found_returns_none():
    def handler(req):
        return httpx.Response(404, json={"data": None, "errors": [{"code": 404, "msg": "trace not found"}]})

    assert await _store(handler).get("deadbeef") is None


async def test_search_passes_params_and_parses():
    body = load("jaeger_trace_handmade.json")
    seen = {}

    def handler(req: httpx.Request) -> httpx.Response:
        seen.update(dict(req.url.params))
        return httpx.Response(200, json=body)

    ts = await _store(handler).search(
        service="aichatter", start_us=1, end_us=2, min_duration_us=1500000, error_only=True, limit=7
    )
    assert len(ts) == 1
    assert seen["service"] == "aichatter"
    assert seen["start"] == "1" and seen["end"] == "2"
    assert seen["minDuration"] == "1500000us"
    assert seen["limit"] == "7"
    assert json.loads(seen["tags"]) == {"error": "true"}


async def test_search_without_service_merges_all_services():
    body = load("jaeger_trace_handmade.json")

    def handler(req: httpx.Request) -> httpx.Response:
        if req.url.path == "/api/services":
            return httpx.Response(200, json={"data": ["aichatter", "demo-spring", "jaeger"], "total": 3})
        assert req.url.params["service"] in {"aichatter", "demo-spring"}
        return httpx.Response(200, json=body)

    ts = await _store(handler).search()
    assert [t.trace_id for t in ts] == ["4bf92f3577b34da6a3ce929d0e0e4736"]


async def test_jaeger_down_returns_empty_and_logs_once(caplog):
    def handler(req):
        raise httpx.ConnectError("refused")

    store = _store(handler)
    with caplog.at_level(logging.WARNING, logger="tracer.store"):
        assert await store.search(service="aichatter") == []
        assert await store.get("abc") is None
        assert await store.services() == []
    warnings = [r for r in caplog.records if r.levelno == logging.WARNING]
    assert len(warnings) == 3
    assert all("Jaeger" in r.getMessage() for r in warnings)
    assert store.last_ok is False


async def test_jaeger_bad_json_returns_empty():
    def handler(req):
        return httpx.Response(200, text="<html>")

    assert await _store(handler).search(service="x") == []
