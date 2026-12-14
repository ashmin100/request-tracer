"""서비스 지도의 주소별 집계. 노드마다 들어온 주소(처음 시작한 노드는 시작한 요청)와, 주소 하나로 요청 거르기."""

from __future__ import annotations

from collections import defaultdict
from typing import TYPE_CHECKING

from pydantic import BaseModel

from tracer.model import Trace
from tracer.spans import percentile

if TYPE_CHECKING:
    from tracer.service_map import Hop


class RouteStat(BaseModel):
    route: str
    calls: int
    avg_ms: float | None
    p90_ms: float | None
    errors: int


def node_routes(hops_by_trace: dict[str, list[Hop]]) -> dict[str, list[RouteStat]]:
    """노드 -> 주소별 호출 수·시간·에러 수. 호출 수 많은 순."""
    by: dict[str, dict[str, list[Hop]]] = defaultdict(lambda: defaultdict(list))
    for hs in hops_by_trace.values():
        for h in hs:
            by[h.target][h.route].append(h)
    out = {}
    for node, routes in by.items():
        rows = []
        for route, hs in routes.items():
            xs = [h.span.duration_us / 1000 for h in hs if not h.span.in_progress]  # 진행 중인 구간은 시간이 아직 없다
            rows.append(RouteStat(route=route, calls=len(hs), avg_ms=round(sum(xs) / len(xs), 2) if xs else None,
                                  p90_ms=round(percentile(xs, 0.9), 2) if xs else None,
                                  errors=sum(h.error for h in hs)))
        out[node] = sorted(rows, key=lambda r: (-r.calls, r.route))
    return out


def traces_with_route(traces: list[Trace], hops_by_trace: dict[str, list[Hop]], route: str,
                      node: str | None = None) -> list[Trace]:
    """그 주소를 거친 요청만, 원래 순서대로. node 를 주면 그 카드로 들어온 그 주소만 본다
    (다른 카드에 같은 이름의 주소가 있어도 섞이지 않게)."""
    return [t for t in traces if any(h.route == route and (node is None or h.target == node)
                                     for h in hops_by_trace.get(t.trace_id, []))]
