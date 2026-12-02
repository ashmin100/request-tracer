"""자동 계측이 없는 HTTP 클라이언트 호출을 span 으로: 상태 코드 기록, 4xx/5xx 는 ERROR."""
import pytest
from langchain_core.tools import tool
from opentelemetry.trace import SpanKind, StatusCode

from reqtrace import SpanBuilder, aspan, record_http_status, tool_error_swallowed
from tests.conftest import by_name


@pytest.fixture
def helper_tracer(tracer, monkeypatch):
    monkeypatch.setattr("reqtrace.spans.get_tracer", lambda: tracer)
    return tracer


async def test_error_status_marks_span_error_with_short_body(helper_tracer, exporter):
    async with aspan("file.fetch_text", {"http.request.method": "GET"}, SpanKind.CLIENT) as s:
        record_http_status(s, 401, "유효하지 않은 토큰입니다" + "x" * 500)
    span = by_name(exporter.get_finished_spans(), "file.fetch_text")[0]
    assert span.status.status_code == StatusCode.ERROR
    assert span.status.description.startswith("HTTP 401: 유효하지 않은 토큰입니다")
    assert len(span.status.description) <= len("HTTP 401: ") + 200
    assert span.attributes["http.response.status_code"] == 401


async def test_success_status_is_not_error(helper_tracer, exporter):
    async with aspan("file.fetch_text") as s:
        record_http_status(s, 200)
    span = by_name(exporter.get_finished_spans(), "file.fetch_text")[0]
    assert span.status.status_code != StatusCode.ERROR
    assert span.attributes["http.response.status_code"] == 200


async def test_exception_after_status_keeps_status_message(helper_tracer, exporter):
    with pytest.raises(RuntimeError):
        async with aspan("file.fetch_text") as s:
            record_http_status(s, 500, "서버 오류")
            raise RuntimeError("조회 실패 (HTTP 500): 서버 오류" + "y" * 900)
    span = by_name(exporter.get_finished_spans(), "file.fetch_text")[0]
    assert span.status.description == "HTTP 500: 서버 오류"
    assert span.events[0].name == "exception"
    assert span.events[0].attributes["exception.message"] == "HTTP 500: 서버 오류"


async def test_tool_error_swallowed_lands_on_tool_span(helper_tracer, exporter):
    @tool
    async def load(x: str) -> str:
        """읽기"""
        tool_error_swallowed(None, "file_fetch_failed")
        return "못 읽음"

    sb = SpanBuilder(tracer=helper_tracer)
    async for e in load.astream_events({"x": "a"}, version="v2"):
        sb.observe(e)
    sb.close_all()
    spans = exporter.get_finished_spans()
    tool_span = by_name(spans, "execute_tool load")[0]
    assert [(e.name, dict(e.attributes)) for e in tool_span.events] == [
        ("tool.error_swallowed", {"exception.type": "file_fetch_failed"})]
    assert by_name(spans, "agent.run")[0].events == ()
