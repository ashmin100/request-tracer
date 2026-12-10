"""대표 흐름: 가장 흔한 주소로 들어온 요청 중 걸린 시간이 가운데인 하나가 노드 사이를 지나간 순서."""

from __future__ import annotations

from collections import Counter
from typing import TYPE_CHECKING, Callable

from pydantic import BaseModel

from tracer.io import preview, query_of
from tracer.model import Trace
from tracer.spans import display_name, route_of

if TYPE_CHECKING:
    from tracer.service_map import Hop


class FlowStep(BaseModel):
    source: str
    target: str
    calls: int
    ms: float
    errors: int
    names: dict[str, int]


class Flow(BaseModel):
    trace_id: str
    route: str
    query: str | None
    total_ms: float
    picked_from: int  # 같은 주소로 들어온 후보 요청 수
    steps: list[FlowStep]


def representative_flow(traces: list[Trace], hops_by_trace: dict[str, list[Hop]],
                        total_ms: Callable[[Trace], float], route: str | None = None) -> Flow | None:
    """route 를 주면(이미 그 주소로 거른 요청들) 모든 후보를 그 주소 이름으로 묶는다."""
    # 진행 중·끊긴 요청은 걸린 시간이 실제보다 짧게 잡혀 가운데 값을 끌어내리므로 뺀다
    routes = {t.trace_id: route or r for t in traces
              if not t.in_progress and not t.incomplete
              and any(h.source is not None for h in hops_by_trace.get(t.trace_id, []))
              and (r := route_of(t)) is not None}
    if not routes:
        return None
    route = route or min(Counter(routes.values()).items(), key=lambda x: (-x[1], x[0]))[0]
    cands = sorted((t for t in traces if routes.get(t.trace_id) == route), key=lambda t: (total_ms(t), t.trace_id))
    t = cands[(len(cands) - 1) // 2]

    steps: list[FlowStep] = []
    spans: list[list[tuple[int, int]]] = []  # 단계별 (시작, 끝). 동시에 나간 호출의 겹친 시간은 한 번만 센다
    for h in hops_by_trace[t.trace_id]:
        if h.source is None:
            continue
        # 같은 선을 연달아 지나간 호출(모델 여러 번 등)은 한 단계로 묶는다
        if not steps or (steps[-1].source, steps[-1].target) != (h.source, h.target):
            steps.append(FlowStep(source=h.source, target=h.target, calls=0, ms=0, errors=0, names={}))
            spans.append([])
        s = steps[-1]
        s.calls += 1
        if not h.span.in_progress:
            spans[-1].append((h.span.start_us, h.span.start_us + h.span.duration_us))
        s.errors += h.error
        name = display_name(h.span)
        s.names[name] = s.names.get(name, 0) + 1
    for s, iv in zip(steps, spans):
        s.ms = round(_union_us(iv) / 1000, 2)
    return Flow(trace_id=t.trace_id, route=route, query=preview(query_of(t), 80), total_ms=round(total_ms(t), 2),
                picked_from=len(cands), steps=steps)


def _union_us(iv: list[tuple[int, int]]) -> int:
    total, end = 0, None
    for a, b in sorted(iv):
        if end is None or a > end:
            total, end = total + b - a, b
        elif b > end:
            total, end = total + b - end, b
    return total
