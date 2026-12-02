"""LangChain astream_events(v2) 를 OpenTelemetry span 으로 바꾸는 계측 패키지."""

from reqtrace.otel_setup import get_tracer, setup_tracing
from reqtrace.span_builder import NoopBuilder, SpanBuilder, current_builder, start_builder
from reqtrace.spans import (
    aspan,
    callback_handlers,
    es_write,
    file_download,
    guard_retry,
    parse,
    precheck_span,
    record_http_status,
    record_precheck,
    retrieval_documents,
    span,
    stage,
    stream_first_chunk,
    stream_hold,
    tool_error_swallowed,
    trace_route,
    traced,
)

__all__ = [
    "NoopBuilder", "SpanBuilder", "aspan", "callback_handlers", "current_builder", "es_write", "file_download", "get_tracer", "guard_retry",
    "parse", "precheck_span", "record_http_status", "record_precheck", "retrieval_documents", "setup_tracing", "span", "stage", "start_builder", "stream_first_chunk", "stream_hold", "tool_error_swallowed", "trace_route", "traced",
]
