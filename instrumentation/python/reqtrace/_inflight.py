"""진행 중 구간 표시. OpenTelemetry 는 끝난 span 만 내보내므로, 긴 구간이 열리는 순간 같은 부모 아래에
길이 0 에 가까운 span.started 를 만들어 바로 끝낸다. 분석 쪽은 같은 span_id 의 진짜 span 이 도착하면
표시를 숨긴다. TRACE_INFLIGHT_MARKERS=false 면 만들지 않는다.
"""

from __future__ import annotations

import os
import time

from opentelemetry import context as otel_context
from opentelemetry import trace
from opentelemetry.trace import Span

MARKER_NAME = "span.started"

_PREFIX_KINDS = (
    ("chat ", "llm"), ("execute_tool ", "tool"), ("subagent ", "subagent"), ("agent.", "agent"),
    ("es.", "es"), ("parse ", "parse"), ("image.extract", "image"),
    ("stream.hold", "hold"), ("content.precheck", "precheck"), ("chunk", "chunk"), ("embed", "embed"),
    ("rerank", "rerank"), ("file.", "http"), ("memory.", "http"),
    # 경로·백그라운드 작업 루트(trace_route)
    ("docsbot.", "agent"), ("chat.", "agent"), ("deep_research.", "agent"), ("learn.", "agent"),
)


def markers_enabled() -> bool:
    return os.getenv("TRACE_INFLIGHT_MARKERS", "true").strip().lower() != "false"


def kind_of(name: str) -> str | None:
    return next((kind for prefix, kind in _PREFIX_KINDS if name.startswith(prefix)), None)


def emit_marker(tracer: trace.Tracer, span: Span, parent: otel_context.Context | None, name: str) -> None:
    """span 이 열렸다는 표시를 parent 아래에 내보낸다. 알 수 없는 이름이거나 꺼져 있으면 아무것도 안 한다."""
    kind = kind_of(name)
    if kind is None or not span.is_recording() or not markers_enabled():
        return
    start_ns = getattr(span, "start_time", None) or time.time_ns()
    marker = tracer.start_span(MARKER_NAME, context=parent, attributes={
        "app.inflight.span_id": format(span.get_span_context().span_id, "016x"),
        "app.inflight.name": name,
        "app.inflight.kind": kind,
        "app.inflight.start_us": start_ns // 1000,
    })
    marker.end()
