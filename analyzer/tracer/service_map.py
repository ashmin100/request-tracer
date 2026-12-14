"""서비스 지도. 서비스 경계를 넘는 부모-자식 span 을 간선으로, 추적되지 않는 LLM·ES·파일 서버·DB·웹 검색은
그쪽으로 나간 span 으로 가상 노드를 만든다."""

from __future__ import annotations

import re
from collections import Counter, defaultdict
from typing import NamedTuple

from pydantic import BaseModel

from tracer.io import preview, query_of
from tracer.map_change import CompareInfo, Entry, NodeChange, version_change
from tracer.map_flow import Flow, representative_flow
from tracer.map_routes import RouteStat, node_routes, traces_with_route
from tracer.map_security import NodeSecurity, node_security
from tracer.model import Span, Trace
from tracer.rules import Cause
from tracer.security import classify, provider, url_read_tools_from_env, web_search_tools_from_env
from tracer.spans import display_name, is_cancelled, is_db, is_es, is_llm, is_tool, is_user_trace, percentile, text

TOP_STEPS = 5
TOP_TRACES = 5


class StepStat(BaseModel):
    name: str
    calls: int
    own_avg_ms: float  # 자식 구간과 겹치는 시간을 뺀, 이 단계가 직접 쓴 시간
    own_p90_ms: float


class SlowTrace(BaseModel):
    trace_id: str
    start_us: int
    ms: float  # 이 요청이 이 노드에서 보낸 시간(들어온 span 합)
    query: str | None = None


class NodeCause(BaseModel):
    rule_id: str
    requests: int


class ServiceNode(BaseModel):
    name: str
    calls: int
    cause_ratio: float
    error_ratio: float
    kind: str = "service"  # service | llm | es | file | db | search | url
    external: bool = False  # 회사 밖으로 나가는 대상(사내 목록에 없는 LLM 제공자, 웹 검색·웹 페이지 읽기)
    avg_ms: float | None = None  # 이 노드로 들어온 첫 span 의 시간
    p90_ms: float | None = None
    slow_steps: list[StepStat] = []
    slow_traces: list[SlowTrace] = []
    causes: list[NodeCause] = []
    routes: list[RouteStat] = []  # 들어온 주소별. 요청을 시작한 노드는 시작한 요청별
    security: NodeSecurity | None = None  # 이 노드를 거친 들어온 요청이 없으면 None
    change: NodeChange | None = None  # 비교할 숫자가 없으면 None


class ServiceEdge(BaseModel):
    source: str
    target: str
    calls: int
    avg_ms: float
    p90_ms: float | None = None
    errors: int = 0


class ServiceMap(BaseModel):
    nodes: list[ServiceNode]
    edges: list[ServiceEdge]
    flow: Flow | None = None
    limited: bool = False  # 기간 안 요청이 읽기 한도를 넘어 최근 것만으로 그렸다
    limit: int | None = None  # 읽기 한도(요청 수)
    compare: CompareInfo | None = None


def _node(s: Span, internal: set[str]) -> tuple[str, str]:
    if is_llm(s):
        return provider(s) or "llm", "llm"
    if is_es(s):
        return "elasticsearch", "es"
    if s.name == "file.download":
        return "file-server", "file"
    return s.service, "service"


def _map_node(s: Span, parent: tuple[str, str] | None, parent_service: str | None, internal: set[str],
              web: re.Pattern[str], url: re.Pattern[str]) -> tuple[str, str]:
    name, kind = _node(s, internal)
    if kind != "service":
        return name, kind
    if s.kind == "client" and is_db(s):
        return "database", "db"
    if is_tool(s):
        c = classify(s, internal, web, url)
        if c is not None:
            return ("web-search", "search") if c[0] == "search" else ("web-page", "url")
    # 가상 노드 span 안에서 같은 프로세스가 남긴 구간(ES 클라이언트의 HTTP 등)은 그 가상 노드 몫이다
    if parent is not None and parent[1] != "service" and parent_service == s.service:
        return parent
    return name, kind


def _node_map(t: Trace, internal: set[str], web: re.Pattern[str], url: re.Pattern[str]) -> dict[str, tuple[str, str]]:
    """span_id -> (노드 이름, 종류)."""
    by_id = {s.span_id: s for s in t.spans}
    node_of: dict[str, tuple[str, str]] = {}

    def node(s: Span, depth: int = 0) -> tuple[str, str]:
        if s.span_id not in node_of:
            p = by_id.get(s.parent_id or "")
            pn = node(p, depth + 1) if p is not None and depth < 200 else None  # 순환 참조 방지
            node_of[s.span_id] = _map_node(s, pn, p.service if p is not None else None, internal, web, url)
        return node_of[s.span_id]

    for s in t.spans:
        node(s)
    return node_of


class Hop(NamedTuple):
    """노드 경계를 넘어 들어간 첫 span 하나."""
    source: str | None  # 부른 노드. 요청을 시작한 span 이면 None
    target: str
    span: Span
    route: str  # 이 span 또는 가장 가까운 위쪽 SERVER span 의 "메서드 주소". 둘 다 없으면 span 이름
    error: bool  # 사용자가 중단한 요청의 에러는 뺀다


def _route_key(s: Span) -> str | None:
    r = text(s, "http.route")
    if s.kind != "server" or not r:
        return None
    m = text(s, "http.request.method") or text(s, "http.method")
    return f"{m} {r}" if m else r


def hops(t: Trace, internal: set[str], web: re.Pattern[str] | None = None,
         url: re.Pattern[str] | None = None, node_of: dict[str, tuple[str, str]] | None = None) -> list[Hop]:
    """시작 시각 순으로, 노드 경계를 넘는 span 마다 하나. node_of 는 이미 구한 _node_map 결과."""
    node_of = node_of or _node_map(t, internal, web or web_search_tools_from_env(), url or url_read_tools_from_env())
    by_id = {s.span_id: s for s in t.spans}
    cancelled = is_cancelled(t)

    def route(s: Span) -> str:
        # 같은 서비스 안에서만 올라간다. 다른 서비스의 주소를 빌려 오면 그 서비스의 「들어온 주소」가 섞인다
        p, depth, server = s, 0, None
        while p is not None and p.service == s.service and depth < 200:
            if k := _route_key(p):
                return k
            if server is None and p.kind == "server":
                server = p
            p, depth = by_id.get(p.parent_id or ""), depth + 1
        return display_name(server or s)

    out = []
    for s in sorted(t.spans, key=lambda x: x.start_us):
        name = node_of[s.span_id][0]
        parent = node_of.get(s.parent_id or "")
        if parent is not None and parent[0] == name:
            continue
        out.append(Hop(parent[0] if parent else None, name, s, route(s), bool(s.error and not cancelled)))
    return out


def _own_us(s: Span, kids: list[Span]) -> int:
    """자식 구간(겹치면 합쳐서)과 겹치는 시간을 뺀 시간."""
    covered, cur = 0, None
    for a, b in sorted((max(c.start_us, s.start_us), min(c.end_us, s.end_us)) for c in kids):
        if b <= a:
            continue
        if cur is None or a > cur[1]:
            covered += cur[1] - cur[0] if cur else 0
            cur = [a, b]
        else:
            cur[1] = max(cur[1], b)
    covered += cur[1] - cur[0] if cur else 0
    return max(s.duration_us - covered, 0)


def _ms(xs: list[float]) -> tuple[float | None, float | None]:
    return (round(sum(xs) / len(xs), 2), round(percentile(xs, 0.9), 2)) if xs else (None, None)


def build_service_map(traces: list[Trace], causes: dict[str, list[Cause]], internal_providers: set[str],
                      web: re.Pattern[str] | None = None, url: re.Pattern[str] | None = None,
                      route: str | None = None, route_node: str | None = None) -> ServiceMap:
    """route 를 주면 그 주소를 거친 요청만으로 그린다. route_node 를 주면 그 카드로 들어온 그 주소만 본다."""
    web = web or web_search_tools_from_env()
    url = url or url_read_tools_from_env()
    nm = {t.trace_id: _node_map(t, internal_providers, web, url) for t in traces}
    hs = {t.trace_id: hops(t, internal_providers, node_of=nm[t.trace_id]) for t in traces}
    if route is not None:
        # 주소 목록과 같은 기준(사용자가 보낸 요청)으로 걸러야 줄의 숫자와 다시 그린 지도가 맞는다
        traces = traces_with_route([t for t in traces if is_user_trace(t)], hs, route, route_node)
        hs = {t.trace_id: hs[t.trace_id] for t in traces}
    calls: dict[str, int] = defaultdict(int)
    kinds: dict[str, str] = {}
    touched: dict[str, int] = defaultdict(int)
    with_cause: dict[str, int] = defaultdict(int)
    with_error: dict[str, int] = defaultdict(int)
    node_ms: dict[str, list[float]] = defaultdict(list)
    node_rules: dict[str, Counter[str]] = defaultdict(Counter)
    node_traces: dict[str, list[SlowTrace]] = defaultdict(list)
    step_own: dict[str, dict[str, list[float]]] = defaultdict(lambda: defaultdict(list))
    edge_ms: dict[tuple[str, str], list[float]] = defaultdict(list)
    edge_err: dict[tuple[str, str], int] = defaultdict(int)
    entries: dict[str, list[Entry]] = defaultdict(list)  # 서비스 카드별 요청 기록(버전 비교용)
    for t in traces:
        by_id = {s.span_id: s for s in t.spans}
        kids: dict[str, list[Span]] = defaultdict(list)
        for s in t.spans:
            if s.parent_id in by_id:
                kids[s.parent_id].append(s)
        node_of = nm[t.trace_id]

        span_rules: dict[str, set[str]] = defaultdict(set)
        for c in causes.get(t.trace_id, []):
            span_rules[c.span_id].add(c.rule_id)
        seen, errored = set(), set()
        rules_in: dict[str, set[str]] = defaultdict(set)
        in_ms: dict[str, float] = defaultdict(float)
        cancelled = is_cancelled(t)  # 사용자가 중단한 요청은 오류율에서 뺀다
        inc: dict[str, list[Span]] = defaultdict(list)  # 서비스 카드로 들어온 구간
        for s in t.spans:
            name, kind = node_of[s.span_id]
            kinds[name] = kind
            seen.add(name)
            rules_in[name] |= span_rules.get(s.span_id, set())
            if s.error and not cancelled:
                errored.add(name)
            if not s.in_progress:
                key = display_name(s)
                step_own[name][key].append(_own_us(s, kids[s.span_id]) / 1000)
            parent = node_of.get(s.parent_id or "")
            if parent is None or parent[0] != name:  # 이 노드로 들어오는 첫 span
                calls[name] += 1
                if kind == "service":
                    inc[name].append(s)
                if not s.in_progress:
                    node_ms[name].append(s.duration_us / 1000)
                    in_ms[name] += s.duration_us / 1000
                if parent is not None:
                    edge_ms[(parent[0], name)].append(s.duration_us / 1000)
                    edge_err[(parent[0], name)] += bool(s.error and not cancelled)
        for n, ss in inc.items():
            first = min(ss, key=lambda x: x.start_us)
            entries[n].append(Entry(first.start_us, first.version, [x.duration_us / 1000 for x in ss if not x.in_progress],
                                    len(ss), n in errored))
        q = preview(query_of(t), 80)
        for n in seen:
            touched[n] += 1
            with_cause[n] += bool(rules_in[n])
            with_error[n] += n in errored
            node_rules[n].update(rules_in[n])
            if n in in_ms:
                node_traces[n].append(SlowTrace(trace_id=t.trace_id, start_us=t.start_us,
                                                ms=round(in_ms[n], 2), query=q))

    def steps(n: str) -> list[StepStat]:
        out = []
        for k, v in step_own[n].items():
            avg, p90 = _ms(v)
            out.append(StepStat(name=k, calls=len(v), own_avg_ms=avg, own_p90_ms=p90))
        return sorted(out, key=lambda x: -x.own_avg_ms)[:TOP_STEPS]

    routes = node_routes({t.trace_id: hs[t.trace_id] for t in traces if is_user_trace(t)})  # 보안 숫자와 같은 기준
    security = node_security(traces, hs, internal_providers, web, url)
    nodes = []
    for n in touched:
        avg, p90 = _ms(node_ms[n])
        nodes.append(ServiceNode(
            name=n, calls=calls[n], kind=kinds[n], cause_ratio=round(with_cause[n] / touched[n], 4),
            error_ratio=round(with_error[n] / touched[n], 4),
            external=kinds[n] in ("search", "url") or (kinds[n] == "llm" and n not in internal_providers),
            avg_ms=avg, p90_ms=p90, slow_steps=steps(n),
            slow_traces=sorted(node_traces[n], key=lambda x: -x.ms)[:TOP_TRACES],
            causes=[NodeCause(rule_id=r, requests=k) for r, k in node_rules[n].most_common()],
            routes=routes.get(n, []), security=security.get(n),
            change=NodeChange(version=v) if (v := version_change(entries.get(n, []))) else None))
    edges = [ServiceEdge(source=a, target=b, calls=len(v), avg_ms=round(sum(v) / len(v), 2),
                         p90_ms=round(percentile(v, 0.9), 2), errors=edge_err[(a, b)])
             for (a, b), v in edge_ms.items()]
    # 진행 중인 요청은 대표 흐름 후보가 아니므로 응답 시간이 정해져 있다
    return ServiceMap(nodes=nodes, edges=edges, flow=representative_flow(traces, hs, lambda t: t.response_ms, route),
                      compare=CompareInfo(versions=any(e.version for es in entries.values() for e in es), prev=False))
