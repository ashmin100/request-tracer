"""테스트용 trace 짓기 도우미. 시각은 T0 기준 초 단위로 받는다."""

from __future__ import annotations

import itertools
from typing import Any

from tracer.model import Event, MetricPoint, Span, Trace

T0 = 1_764_640_000_000_000
_ids = itertools.count(1)


def us(t_s: float) -> int:
    return T0 + int(round(t_s * 1_000_000))


def ev(name: str, t_s: float, **attrs: Any) -> Event:
    return Event(name=name, ts_us=us(t_s), attrs=attrs)


def sp(
    name: str,
    a: float,
    b: float,
    *,
    id: str | None = None,
    parent: str | None = None,
    service: str = "aichatter",
    kind: str = "internal",
    attrs: dict[str, Any] | None = None,
    events: list[Event] | None = None,
    error: bool = False,
    msg: str | None = None,
    trace_id: str = "t1",
) -> Span:
    return Span(
        span_id=id or f"s{next(_ids)}",
        parent_id=parent,
        trace_id=trace_id,
        name=name,
        service=service,
        kind=kind,
        start_us=us(a),
        duration_us=int(round((b - a) * 1_000_000)),
        attrs=attrs or {},
        events=events or [],
        error=error,
        error_message=msg,
    )


def tr(*spans: Span, trace_id: str = "t1") -> Trace:
    return Trace(trace_id=trace_id, spans=[s.model_copy(update={"trace_id": trace_id}) for s in spans])


def llm(
    a: float,
    b: float,
    *,
    parent: str = "run",
    model: str = "qwen",
    inp: int | None = 1000,
    out: int | None = 500,
    ft: float | None = None,
    layer: str = "main",
    **kw: Any,
) -> Span:
    """chat span. ft 는 첫 토큰 시각(초)."""
    attrs: dict[str, Any] = {"gen_ai.request.model": model, "app.agent.layer": layer}
    if inp is not None:
        attrs["gen_ai.usage.input_tokens"] = inp
    if out is not None:
        attrs["gen_ai.usage.output_tokens"] = out
    events = list(kw.pop("events", []))
    if ft is not None:
        attrs["app.llm.ttft_ms"] = (ft - a) * 1000
        events.append(ev("first_token", ft))
    attrs.update(kw.pop("attrs", {}))
    return sp(f"chat {model}", a, b, parent=parent, kind="client", attrs=attrs, events=events, **kw)


def base_spans(total: float = 10.0) -> list[Span]:
    """루트 HTTP + agent.run 뼈대."""
    return [
        sp("POST /chat", 0, total, id="root", kind="server"),
        sp("agent.run", 0.1, total, id="run", parent="root"),
    ]


def metric(t_s: float, running: float, waiting: float, source: str = "vllm") -> MetricPoint:
    return MetricPoint(ts_us=us(t_s), running=running, waiting=waiting, source=source)
