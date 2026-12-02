"""서비스 지도. 서비스 경계를 넘는 부모-자식 span 을 간선으로, 추적되지 않는 LLM·ES·파일 서버는
그쪽으로 나간 client span 으로 가상 노드를 만든다."""

from __future__ import annotations

from collections import defaultdict

from pydantic import BaseModel

from tracer.model import Span, Trace
from tracer.rules import Cause
from tracer.security import provider
from tracer.spans import is_cancelled, is_es, is_llm


class ServiceNode(BaseModel):
    name: str
    calls: int
    cause_ratio: float
    error_ratio: float
    kind: str = "service"  # service | llm | es | file


class ServiceEdge(BaseModel):
    source: str
    target: str
    calls: int
    avg_ms: float


class ServiceMap(BaseModel):
    nodes: list[ServiceNode]
    edges: list[ServiceEdge]


def _node(s: Span, internal: set[str]) -> tuple[str, str]:
    if is_llm(s):
        return provider(s) or "llm", "llm"
    if is_es(s):
        return "elasticsearch", "es"
    if s.name == "file.download":
        return "file-server", "file"
    return s.service, "service"


def build_service_map(traces: list[Trace], causes: dict[str, list[Cause]], internal_providers: set[str]) -> ServiceMap:
    calls: dict[str, int] = defaultdict(int)
    kinds: dict[str, str] = {}
    touched: dict[str, int] = defaultdict(int)
    with_cause: dict[str, int] = defaultdict(int)
    with_error: dict[str, int] = defaultdict(int)
    edge_n: dict[tuple[str, str], int] = defaultdict(int)
    edge_us: dict[tuple[str, str], int] = defaultdict(int)
    for t in traces:
        cause_spans = {c.span_id for c in causes.get(t.trace_id, [])}
        node_of = {s.span_id: _node(s, internal_providers) for s in t.spans}
        seen, caused, errored = set(), set(), set()
        cancelled = is_cancelled(t)  # 사용자가 중단한 요청은 오류율에서 뺀다
        for s in t.spans:
            name, kind = node_of[s.span_id]
            kinds[name] = kind
            seen.add(name)
            if s.span_id in cause_spans:
                caused.add(name)
            if s.error and not cancelled:
                errored.add(name)
            parent = node_of.get(s.parent_id or "")
            if parent is None or parent[0] != name:  # 이 노드로 들어오는 첫 span
                calls[name] += 1
                if parent is not None:
                    edge_n[(parent[0], name)] += 1
                    edge_us[(parent[0], name)] += s.duration_us
        for n in seen:
            touched[n] += 1
            with_cause[n] += n in caused
            with_error[n] += n in errored
    nodes = [
        ServiceNode(name=n, calls=calls[n], kind=kinds[n], cause_ratio=round(with_cause[n] / touched[n], 4),
                    error_ratio=round(with_error[n] / touched[n], 4))
        for n in touched
    ]
    edges = [ServiceEdge(source=a, target=b, calls=k, avg_ms=round(edge_us[(a, b)] / k / 1000, 2))
             for (a, b), k in edge_n.items()]
    return ServiceMap(nodes=nodes, edges=edges)
