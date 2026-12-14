"""분석 API. 저장소는 TraceStore 로만 보고, Jaeger 가 꺼져 있어도 500 대신 빈 결과를 준다.

시각 파라미터 from/to 는 epoch 마이크로초다(응답의 *_us 와 같은 단위).
Jaeger 상태는 응답 헤더 X-Jaeger-Status(ok|down)와 /healthz 로 알린다.
"""

from __future__ import annotations

import math
import os
import re
import time
from collections import Counter, defaultdict
from typing import Annotated, Any, Literal

from dataclasses import dataclass

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from pydantic import BaseModel

from tracer.baseline import DEFAULT_WINDOW_HOURS, GROUPS, WINDOWS, Baseline, load_config, span_group_values
from tracer.compare import CompareRow, compare
from fastapi.concurrency import run_in_threadpool

from tracer import logs
from tracer.errors import ErrorGroup, group_errors
from tracer.logs import LogSources, TraceLogs
from tracer.tokens import TraceTokens, UsualFirstCall, subtree_tokens, trace_tokens
from tracer.precheck import Precheck, PrecheckSummary, is_precheck, prechecks
from tracer.precheck import summarize as summarize_prechecks
from tracer.inflight import materialize
from tracer.io import answer_of, chatroom_of, preview, query_of, span_io
from tracer.metrics import LlmIntervals, MetricsCollector, estimate_from_traces
from tracer.model import Event, MetricPoint, Span, Trace
from tracer.rules import Cause, run_rules
from tracer.security import SecurityReport, SecuritySummary, internal_providers_from_env, report, summarize
from tracer.map_change import with_prev
from tracer.service_map import ServiceMap, _node, build_service_map
from tracer.spans import duration_key, gen_tps, http_failed, is_asgi_internal, is_cancelled, is_user_trace, text, route_of, is_es, is_llm, is_parse, is_tool, layer, model_of, num, percentile, ttft_ms
from tracer.store import TraceStore

HOUR_US = 3600 * 1_000_000
SORT_SCAN_LIMIT = 1000  # sort=tokens 일 때 기간 안에서 읽는 요청 수
MAP_LIMIT = 500  # 서비스 지도가 기간 안에서 읽는 요청 수(최근 것부터)
TRACE_ID = re.compile(r"[0-9a-f]{32}")
BASELINE_TTL_S = 60


@dataclass(frozen=True)
class BaselineParams:
    """평소 값 선택. 기간은 from/to(직접 입력)가 있으면 그것, 없으면 window 시간."""
    from_us: int | None
    to_us: int | None
    window_hours: int | None  # None = 요청에 없음(기본 168)
    group: tuple[str, ...]
    max_traces: int = 300


MAX_TRACES = (300, 1000, 3000)
DEFAULT_BASELINE = BaselineParams(None, None, None, ())


def baseline_params(
    baseline_from_us: Annotated[int | None, Query(description="평소 값 기간 시작(epoch µs). to 와 함께")] = None,
    baseline_to_us: Annotated[int | None, Query(description="평소 값 기간 끝(epoch µs)")] = None,
    baseline_window: Annotated[int | None, Query(description=f"평소 값 기간(시간): {WINDOWS}, 기본 168")] = None,
    baseline_group: Annotated[str | None, Query(description="비교 조건, 쉼표로 여러 개: route,model,file_ext")] = None,
    baseline_max_traces: Annotated[int, Query(description=f"평소 계산에 읽는 추적 수 상한: {MAX_TRACES}")] = 300,
) -> BaselineParams:
    if baseline_max_traces not in MAX_TRACES:
        raise HTTPException(422, f"baseline_max_traces 는 {list(MAX_TRACES)} 중 하나")
    if (baseline_from_us is None) != (baseline_to_us is None):
        raise HTTPException(422, "baseline_from_us 와 baseline_to_us 는 함께 줘야 한다")
    if baseline_from_us is not None and baseline_from_us >= baseline_to_us:
        raise HTTPException(422, "baseline_from_us 는 baseline_to_us 보다 앞이어야 한다")
    if baseline_window is not None and baseline_window not in WINDOWS:
        raise HTTPException(422, f"baseline_window 는 {list(WINDOWS)} 중 하나")
    group: tuple[str, ...] = ()
    if baseline_group is not None:
        parts = [p.strip() for p in baseline_group.split(",")]
        if any(p not in GROUPS for p in parts):
            raise HTTPException(422, f"baseline_group 은 {list(GROUPS)} 를 쉼표로")
        group = tuple(g for g in GROUPS if g in parts)
    return BaselineParams(baseline_from_us, baseline_to_us, baseline_window, group, baseline_max_traces)


BaselineQ = Annotated[BaselineParams, Depends(baseline_params)]


class BaselineInfo(BaseModel):
    requested_from_us: int | None
    requested_to_us: int | None
    actual_earliest_us: int | None  # 실제로 읽은 기록 중 가장 이른 시각
    traces_scanned: int
    max_traces: int | None


def baseline_info(b: Baseline) -> BaselineInfo:
    return BaselineInfo(requested_from_us=b.from_us, requested_to_us=b.to_us, actual_earliest_us=b.actual_earliest_us,
                        traces_scanned=b.traces_scanned, max_traces=b.max_traces)


class TraceSummary(BaseModel):
    trace_id: str
    started_us: int
    root_name: str
    service: str
    total_ms: float
    tokens_in: int
    tokens_out: int
    error: bool
    cancelled: bool  # 사용자가 중단한 요청(오류율·오류 묶음에서 뺀다)
    query_preview: str | None  # 질문 앞 80자(개발 서버에서만 있음)
    in_progress: bool  # 아직 끝나지 않은 요청(응답 뒤 작업만 남은 경우 포함)
    incomplete: bool  # 루트 없이 끊긴 요청
    background_ms: float | None  # 응답 뒤 작업 시간(응답이 끝난 뒤 마지막 작업이 끝날 때까지), 없으면 null
    background_in_progress: bool  # 응답은 끝났고 응답 뒤 작업이 아직 도는 중
    precheck_blocked: bool  # 사전 검사에서 막힌 요청
    precheck_hits: int  # 금지어 수 + 개인정보 건수
    causes: list[str]
    model: str | None
    services: list[str]
    span_count: int


class SpanView(Span):
    depth: int
    offset_ms: float
    kind_group: str  # http | llm | tool | es | parse | image | precheck | hold | agent | db | other
    layer: str | None
    ttft_ms: float | None
    tokens_in: int | None
    tokens_out: int | None
    tokens_per_sec: float | None
    skill: str | None  # 이 구간이 쓴 스킬(app.skill.name)
    io: dict[str, Any] | None  # 입력·출력 원문(개발 서버에서만, 없으면 null)
    tokens_in_total: int | None  # 자기 + 모든 하위 LLM 호출 입력 합(LLM 이 없으면 null)
    tokens_out_total: int | None
    background: bool  # 응답이 끝난 뒤에도 이어진 구간


class TraceDetail(BaseModel):
    trace_id: str
    started_us: int
    total_ms: float
    root_name: str
    services: list[str]
    usual_total_ms: float | None  # 같은 루트 이름 요청의 평소 값
    cancelled: bool
    in_progress: bool
    incomplete: bool
    background_ms: float | None
    background_in_progress: bool
    prechecks: list[Precheck]
    skills_used: list[str]  # agent.run 의 app.skills.used, 없으면 구간들의 app.skill.name
    tokens: TraceTokens
    chatroom_id: str | None  # app.chatroom.id(「이 대화 보기」 링크용)
    query: str | None  # 질문 원문(개발 서버에서만)
    answer: str | None  # 답변 원문(개발 서버에서만)
    baseline: BaselineInfo
    spans: list[SpanView]
    causes: list[Cause]
    metrics: list[MetricPoint]
    metrics_source: str


class SpanStat(BaseModel):
    name: str
    service: str
    model: str | None
    route: str | None = None  # baseline_group 에 route 가 있을 때만
    file_ext: str | None = None  # baseline_group 에 file_ext 가 있을 때만
    count: int
    p50_ms: float
    p90_ms: float
    error_ratio: float
    tps_p50: float | None


class DistBin(BaseModel):
    lo_ms: float
    hi_ms: float
    n: int


class SpanDistribution(BaseModel):
    name: str
    count: int
    p50_ms: float | None
    p90_ms: float | None
    min_ms: float | None
    max_ms: float | None
    bins: list[DistBin]
    basis: str  # 무엇과 비교했는지 한 줄
    note: str | None


DIST_BINS = 20
GROUP_LABELS = {"route": "같은 경로", "model": "같은 모델", "file_ext": "같은 형식"}


def dist_bins(ds: list[float]) -> list[DistBin]:
    """최댓값/최솟값이 20배를 넘으면 로그 간격, 아니면 같은 간격 20칸."""
    lo, hi = min(ds), max(ds)
    if hi == lo:
        return [DistBin(lo_ms=round(lo, 1), hi_ms=round(hi, 1), n=len(ds))]
    if lo > 0 and hi / lo > 20:
        edges = [lo * (hi / lo) ** (i / DIST_BINS) for i in range(DIST_BINS + 1)]
        pos = [math.log(v / lo) / math.log(hi / lo) for v in ds]
    else:
        edges = [lo + (hi - lo) * i / DIST_BINS for i in range(DIST_BINS + 1)]
        pos = [(v - lo) / (hi - lo) for v in ds]
    n = [0] * DIST_BINS
    for p in pos:
        n[min(int(p * DIST_BINS), DIST_BINS - 1)] += 1
    return [DistBin(lo_ms=round(edges[i], 1), hi_ms=round(edges[i + 1], 1), n=n[i]) for i in range(DIST_BINS)]


def window_label(bp: BaselineParams) -> str:
    if bp.from_us is not None:
        return "지정 기간"
    h = bp.window_hours or DEFAULT_WINDOW_HOURS
    return f"최근 {h // 24}일" if h > 24 and h % 24 == 0 else f"최근 {h}시간"


class ServiceStat(BaseModel):
    name: str
    kind: str
    requests: int
    p50_ms: float
    p90_ms: float
    error_rate: float


class Overview(BaseModel):
    requests: int
    p50_ms: float | None  # 요청 전체 시간
    p90_ms: float | None
    p90_prev_ms: float | None  # 바로 앞 같은 길이 기간의 p90
    error_requests: int
    error_ratio: float
    cause_ratio: float
    rule_counts: dict[str, int]
    services: list[ServiceStat]
    error_groups: int
    jaeger: bool
    metrics_source: str
    baseline: BaselineInfo


class ThreadSummary(BaseModel):
    """채팅방 단위(요청들의 묶음). 사람 단위 집계는 하지 않는다."""
    chatroom_id: str
    requests: int
    first_us: int
    last_us: int
    total_ms: float
    tokens_in: int
    tokens_out: int
    errors: int
    causes: list[str]
    last_query_preview: str | None


class ThreadRequest(BaseModel):
    trace_id: str
    started_us: int
    query: str | None
    answer_preview: str | None
    total_ms: float
    tokens_in: int
    tokens_out: int
    causes: list[str]
    error: bool


class Thread(BaseModel):
    chatroom_id: str
    requests: list[ThreadRequest]


class CompareRequest(BaseModel):
    trace_ids: list[str]


def kind_group(s: Span) -> str:
    if s.in_progress or s.incomplete:  # 표시로 합성한 구간은 AI 서버가 알려 준 종류
        return str(s.attrs.get("app.inflight.kind") or "other")
    if is_llm(s):
        return "llm"
    if is_tool(s) or s.name.startswith("subagent "):
        return "tool"
    if is_es(s):
        return "es"
    if is_parse(s):
        return "parse"
    if s.name == "image.extract":  # 이미지 내용 추출
        return "image"
    if is_precheck(s):  # 금지어·개인정보 사전 검사
        return "precheck"
    if s.name == "stream.hold":
        return "hold"
    if s.name.startswith("agent."):
        return "agent"
    if "db.system" in s.attrs:
        return "db"
    if s.kind in ("server", "client") or s.name == "file.download":
        return "http"
    return "other"


def tree_order(t: Trace) -> list[tuple[Span, int]]:
    """타임라인용: 루트부터 깊이 우선, 형제는 시작 시각 순. 부모가 trace 밖이면 루트로 본다."""
    ids = {s.span_id for s in t.spans}
    kids: dict[str | None, list[Span]] = defaultdict(list)
    for s in t.spans:
        kids[s.parent_id if s.parent_id in ids else None].append(s)
    out: list[tuple[Span, int]] = []
    seen: set[str] = set()
    stack = [(s, 0) for s in sorted(kids[None], key=lambda s: s.start_us, reverse=True)]
    while stack:
        s, d = stack.pop()
        if s.span_id in seen:
            continue
        seen.add(s.span_id)
        out.append((s, d))
        stack.extend((c, d + 1) for c in sorted(kids[s.span_id], key=lambda c: c.start_us, reverse=True))
    out.extend((s, 0) for s in t.spans if s.span_id not in seen)  # 순환 참조로 못 닿은 것
    return out


def _services(t: Trace) -> list[str]:
    return list(dict.fromkeys(s.service for s in sorted(t.spans, key=lambda s: s.start_us)))


def _tokens(t: Trace, key: str) -> int:
    return int(sum(num(s, key) or 0 for s in t.spans if is_llm(s)))


class Analyzer:
    def __init__(self, store: TraceStore, collector: MetricsCollector | None = None) -> None:
        self.store = store
        self.collector = collector
        self.internal = internal_providers_from_env()
        self.config = load_config()
        self._baselines: dict[tuple, tuple[float, Baseline]] = {}
        self.clock = time.time  # 테스트에서 바꿔 끼운다

    def total_ms(self, t: Trace) -> float:
        """응답까지 걸린 시간. 응답이 아직 안 끝났으면 지금까지 걸린 시간."""
        return (self.now_us() - t.start_us) / 1000 if t.in_progress and not t.background() else t.response_ms

    @staticmethod
    def background_fields(t: Trace) -> dict[str, Any]:
        """응답 뒤 작업 시간. 아직 열린 구간은 지금까지로 합성돼 있어 그대로 지금까지 걸린 시간이 된다."""
        return {"background_ms": t.background_ms,
                "background_in_progress": any(s.in_progress for s in t.background())}

    def now_us(self) -> int:
        return int(self.clock() * 1e6)

    def _materialize(self, t: Trace) -> Trace:
        return materialize(t, self.now_us(), int(self.config["in_progress_grace_s"] * 1e6))

    async def search(self, **kw: Any) -> list[Trace]:
        """저장소 조회 + 진행 중 구간 합성(표시 span 은 여기서 걷어낸다)."""
        return [self._materialize(t) for t in await self.store.search(**kw)]

    async def get(self, trace_id: str) -> Trace | None:
        t = await self.store.get(trace_id)
        return self._materialize(t) if t is not None else None

    @property
    def jaeger_ok(self) -> bool:
        return getattr(self.store, "last_ok", True) is not False

    @property
    def jaeger(self) -> str:
        if getattr(self.store, "status", None) == "partial":
            return "partial"
        return "ok" if self.jaeger_ok else "down"

    @property
    def metrics_source(self) -> str:
        return "vllm" if self.collector else "trace_estimate"

    async def baseline(self, p: BaselineParams = DEFAULT_BASELINE) -> Baseline:
        """기간별 표본은 60초 캐시한다. 비교 조건은 같은 표본 위에서 고르므로 캐시 키에 넣지 않는다."""
        period = ("range", p.from_us, p.to_us) if p.from_us is not None else ("window", p.window_hours or DEFAULT_WINDOW_HOURS)
        cache_key = (*period, p.max_traces)
        now = time.monotonic()
        hit = self._baselines.get(cache_key)
        if hit and now - hit[0] < BASELINE_TTL_S:
            return hit[1].with_group(p.group)
        if p.from_us is not None:
            start, end = p.from_us, p.to_us
        else:
            end = self.now_us()
            start = end - (p.window_hours or DEFAULT_WINDOW_HOURS) * HOUR_US
        max_traces = p.max_traces
        traces = await self.search(start_us=start, end_us=end, limit=max_traces)
        # 진행 중 요청은 평소 값 표본에서 뺀다
        traces = [t for t in traces if start <= t.start_us <= end and not t.in_progress]
        b = Baseline.from_traces(traces, self.config, from_us=start, to_us=end, max_traces=max_traces)
        self._baselines = {k: v for k, v in self._baselines.items() if now - v[0] < BASELINE_TTL_S}
        if self.jaeger == "ok":  # 부분 결과·장애 중 결과로 만든 평소 값은 캐시하지 않는다
            self._baselines[cache_key] = (now, b)
        return b.with_group(p.group)

    def metrics_for(self, traces: list[Trace], start_us: int, end_us: int) -> list[MetricPoint]:
        if self.collector:
            return self.collector.query(start_us, end_us)
        step = max((end_us - start_us) // 120, 1_000_000)
        return estimate_from_traces(traces, start_us, end_us, step, self.internal)

    async def causes_for(self, traces: list[Trace], p: BaselineParams = DEFAULT_BASELINE) -> dict[str, list[Cause]]:
        b = await self.baseline(p)
        intervals = None if self.collector else LlmIntervals.from_traces(traces, self.internal)  # 요청당 한 번만
        out = {}
        for t in traces:
            if intervals is None:
                pts = self.collector.query(t.start_us, t.end_us)
            else:
                pts = intervals.estimate(t.start_us, t.end_us, max((t.end_us - t.start_us) // 120, 1_000_000))
            out[t.trace_id] = provisional(t, run_rules(t, b, pts))
        return out


def tokens_with_usual(t: Trace, b: Baseline) -> TraceTokens:
    med, low, n = b.first_call_input()
    return trace_tokens(t).model_copy(update={"usual_first_call_input": UsualFirstCall(median=med, min=low, samples=n)})


def skills_used(t: Trace) -> list[str]:
    for run in t.by_name("agent.run"):
        used = run.attrs.get("app.skills.used")
        if isinstance(used, list) and used:
            return list(dict.fromkeys(str(x) for x in used))
    return list(dict.fromkeys(name for s in sorted(t.spans, key=lambda s: s.start_us)
                              if (name := text(s, "app.skill.name"))))


def provisional(t: Trace, causes: list[Cause]) -> list[Cause]:
    """진행 중 요청의 원인은 끝나면 바뀔 수 있다고 표시한다."""
    return [c.model_copy(update={"provisional": True}) for c in causes] if t.in_progress else causes


def window(from_: int | None, to: int | None, default_us: int) -> tuple[int, int]:
    end = to or int(time.time() * 1e6) + 60_000_000
    return (from_ or end - default_us), end


ALL_FROM = 1  # 화면의 「전체 기간」. from 이 없거나 0 이면 기본 기간이 되므로 1 로 보낸다


def fit_all(start: int, end: int, traces: list[Trace]) -> int:
    """「전체 기간」이면 시작을 가장 이른 요청으로 당긴다. 1970년부터 칸을 나누지 않게 하려는 것."""
    if start > ALL_FROM:
        return start
    return min((t.start_us for t in traces), default=end)


FromQ = Annotated[int | None, Query(alias="from", description="epoch 마이크로초")]
ToQ = Annotated[int | None, Query(description="epoch 마이크로초")]


def build_router() -> APIRouter:
    r = APIRouter()

    def an(request: Request) -> Analyzer:
        return request.app.state.analyzer

    @r.get("/healthz")
    async def healthz(request: Request) -> dict[str, Any]:
        a = an(request)
        await a.store.services()  # Jaeger 가 닿는지 한 번 확인
        return {"status": "ok", "jaeger": a.jaeger_ok, "metrics_source": a.metrics_source}

    @r.get("/api/traces", response_model=list[TraceSummary])
    async def list_traces(request: Request, response: Response, service: str | None = None,
                          from_: FromQ = None, to: ToQ = None, min_ms: float | None = None,
                          error: bool = False, q: str | None = None,
                          limit: Annotated[int, Query(ge=1, le=500)] = 100,
                          sort: Annotated[Literal["time", "tokens"], Query(description="time=최근 순, tokens=입력+출력 큰 순")] = "time",
                          bp: BaselineQ = DEFAULT_BASELINE) -> list[TraceSummary]:
        a = an(request)
        start, end = window(from_, to, HOUR_US)
        traces = await a.search(service=service, start_us=start, end_us=end,
                                      min_duration_us=int(min_ms * 1000) if min_ms else None,
                                      error_only=error,
                                      # 토큰 순·검색은 기간 안 전체에서 골라야 하므로 넉넉히 읽고 거른 뒤 자른다.
                                      # 시간 순도 요청 아닌 추적을 빼고 limit 을 채우도록 더 읽는다
                                      limit=SORT_SCAN_LIMIT if sort == "tokens" or q else limit * 3)
        status = a.jaeger  # 목록 조회 자체의 상태(뒤의 평소 값 조회로 덮이지 않게)
        # 서버 기동 때 DB 만들기, 브라우저 페이지 로드, CORS 사전 확인(OPTIONS)처럼 사용자가 보낸 요청이 없는 추적은 목록에서 뺀다
        traces = [t for t in traces if is_user_trace(t)]
        if min_ms:  # 저장소는 응답 뒤 작업까지 합친 길이로 거르므로 응답 시간으로 다시 거른다
            traces = [t for t in traces if a.total_ms(t) >= min_ms]
        if q:
            ids = ("app.chatroom.id", "app.request.id")
            needle = q.lower()
            traces = [t for t in traces if t.trace_id.startswith(q)
                      or any(str(s.attrs.get(k)) == q for s in t.spans for k in ids)
                      or needle in (query_of(t) or "").lower()]
        if sort == "time":
            traces = traces[:limit]
        if sort == "tokens":  # 원인 계산 전에 잘라 둔다
            used = lambda t: _tokens(t, "gen_ai.usage.input_tokens") + _tokens(t, "gen_ai.usage.output_tokens")  # noqa: E731
            traces = sorted(traces, key=lambda t: -used(t))[:limit]
        causes = await a.causes_for(traces, bp)
        response.headers["X-Jaeger-Status"] = status
        if any(t.in_progress for t in traces):
            response.headers["Cache-Control"] = "no-store"
        rows = []
        for t in traces:
            root = t.root()
            main_llm = next((s for s in t.spans if is_llm(s) and layer(t, s) == "main"), None)
            pcs = prechecks(t)
            rows.append(TraceSummary(
                trace_id=t.trace_id, started_us=t.start_us, root_name=root.name if root else "",
                service=root.service if root else "", total_ms=a.total_ms(t),
                in_progress=t.in_progress, incomplete=t.incomplete, query_preview=preview(query_of(t), 80),
                **a.background_fields(t),
                tokens_in=_tokens(t, "gen_ai.usage.input_tokens"), tokens_out=_tokens(t, "gen_ai.usage.output_tokens"),
                error=any(s.error for s in t.spans), cancelled=is_cancelled(t),
                precheck_blocked=any(p.blocked for p in pcs), precheck_hits=sum(p.hits for p in pcs),
                causes=list(dict.fromkeys(c.rule_id for c in causes[t.trace_id])),
                model=model_of(main_llm) if main_llm else None, services=_services(t), span_count=len(t.spans),
            ))
        return rows

    async def _get(a: Analyzer, trace_id: str) -> Trace:
        if not TRACE_ID.fullmatch(trace_id):  # 저장소 경로에 그대로 넣지 않는다
            raise HTTPException(404, {"status": "not_found", "message": "trace id 형식이 아니다(32자리 16진수)"})
        t = await a.get(trace_id)
        if t is None:
            status = "jaeger_down" if a.jaeger == "down" else "not_found"
            raise HTTPException(404, {"status": status, "message": "아직 수집 중이거나 없는 trace"})
        return t

    @r.get("/api/traces/{trace_id}", response_model=TraceDetail)
    async def get_trace(request: Request, trace_id: str, response: Response = None,
                        raw: Annotated[bool, Query(description="SSE 내부 구간(http send/receive)까지")] = False,
                        bp: BaselineQ = DEFAULT_BASELINE) -> TraceDetail:
        a = an(request)
        t = await _get(a, trace_id)
        pad = 30_000_000
        if a.collector:
            pts = a.collector.query(t.start_us - pad, t.end_us + pad)
        else:
            nearby = await a.search(start_us=t.start_us - pad, end_us=t.end_us + pad, limit=200)
            nearby = [x for x in nearby if x.trace_id != t.trace_id] + [t]
            pts = a.metrics_for(nearby, t.start_us - pad, t.end_us + pad)
        b = await a.baseline(bp)
        causes = provisional(t, run_rules(t, b, pts))
        root = t.root()
        usual = b.value(duration_key(root), target=span_group_values(root, route_of(t)))[0] if root else None
        hidden = set() if raw else {s.span_id for s in t.spans if is_asgi_internal(s)}
        causes = [c for c in causes if c.span_id not in hidden]
        totals = subtree_tokens(t)
        views = []
        bg_ids = {s.span_id for s in t.background()}
        for s, depth in tree_order(t):
            if s.span_id in hidden:
                continue
            views.append(SpanView(
                **s.model_dump(), depth=depth, offset_ms=(s.start_us - t.start_us) / 1000, kind_group=kind_group(s),
                layer=layer(t, s) if is_llm(s) else None, ttft_ms=ttft_ms(s) if is_llm(s) else None,
                tokens_in=int(v) if (v := num(s, "gen_ai.usage.input_tokens")) is not None else None,
                tokens_out=int(v) if (v := num(s, "gen_ai.usage.output_tokens")) is not None else None,
                tokens_per_sec=round(v, 1) if is_llm(s) and (v := gen_tps(s)) is not None else None,
                skill=text(s, "app.skill.name"), io=span_io(s),
                tokens_in_total=totals[s.span_id][0] if s.span_id in totals else None,
                tokens_out_total=totals[s.span_id][1] if s.span_id in totals else None,
                background=s.span_id in bg_ids,
            ))
        if t.in_progress and response is not None:
            response.headers["Cache-Control"] = "no-store"
        return TraceDetail(trace_id=t.trace_id, started_us=t.start_us, total_ms=a.total_ms(t),
                           in_progress=t.in_progress, incomplete=t.incomplete, skills_used=skills_used(t),
                           **a.background_fields(t),
                           tokens=tokens_with_usual(t, b), query=query_of(t), answer=answer_of(t), chatroom_id=chatroom_of(t),
                           root_name=root.name if root else "", services=_services(t), usual_total_ms=usual,
                           cancelled=is_cancelled(t), prechecks=prechecks(t), spans=views, causes=causes, metrics=pts, metrics_source=a.metrics_source,
                           baseline=baseline_info(b))

    @r.get("/api/traces/{trace_id}/causes", response_model=list[Cause])
    async def get_causes(request: Request, trace_id: str, bp: BaselineQ = DEFAULT_BASELINE) -> list[Cause]:
        return (await get_trace(request, trace_id, None, raw=False, bp=bp)).causes

    @r.get("/api/logs/sources", response_model=LogSources)
    async def log_sources() -> LogSources:
        return await run_in_threadpool(logs.list_sources)

    @r.get("/api/traces/{trace_id}/logs", response_model=TraceLogs)
    async def trace_logs(request: Request, trace_id: str,
                         files: Annotated[str | None, Query(description="쉼표로 고른 로그 파일")] = None,
                         archive: Annotated[int, Query(ge=0, le=1)] = 0) -> TraceLogs:
        chosen = [f.strip() for f in files.split(",")] if files is not None else logs.files_default()
        if (problem := logs.check_files(chosen)) is not None:
            raise HTTPException(422, problem)
        if not logs.sources():
            return TraceLogs(enabled=False, request_ids=[], lines=[], truncated=False, searched_files=[])
        t = await _get(an(request), trace_id)
        ids: dict[str, list[str]] = defaultdict(list)
        for s in t.spans:
            rid = s.attrs.get("app.request.id")
            if rid not in (None, "") and str(rid) not in ids[s.service]:
                ids[s.service].append(str(rid))
        # 파일 읽기는 막히는 작업이라 스레드에서
        return await run_in_threadpool(logs.search, dict(ids), t.start_us, chosen, bool(archive))

    @r.get("/api/errors", response_model=list[ErrorGroup])
    async def errors(request: Request, response: Response, from_: FromQ = None, to: ToQ = None,
                     swallowed: bool | None = None, service: str | None = None, cancelled: bool = False,
                     bp: BaselineQ = DEFAULT_BASELINE) -> list[ErrorGroup]:
        a = an(request)
        start, end = window(from_, to, 24 * HOUR_US)
        traces = await a.search(service=service, start_us=start, end_us=end, limit=500)
        response.headers["X-Jaeger-Status"] = a.jaeger
        start = fit_all(start, end, traces)
        groups = group_errors(traces, await a.causes_for(traces, bp), swallowed, start, end, cancelled)
        return [g for g in groups if not service or g.service == service]

    @r.get("/api/security/egress", response_model=SecuritySummary)
    async def egress(request: Request, response: Response, from_: FromQ = None, to: ToQ = None) -> SecuritySummary:
        a = an(request)
        start, end = window(from_, to, 24 * HOUR_US)
        traces = await a.search(start_us=start, end_us=end, limit=1000)
        response.headers["X-Jaeger-Status"] = a.jaeger
        return summarize(traces, a.internal, os.getenv("TRACE_CONTENT_ENABLED", "").lower() == "true")

    @r.get("/api/security/precheck", response_model=PrecheckSummary)
    async def precheck_summary(request: Request, response: Response, from_: FromQ = None,
                               to: ToQ = None) -> PrecheckSummary:
        a = an(request)
        start, end = window(from_, to, 24 * HOUR_US)
        traces = await a.search(start_us=start, end_us=end, limit=1000)
        response.headers["X-Jaeger-Status"] = a.jaeger
        return summarize_prechecks(traces)

    @r.get("/api/security/report", response_model=SecurityReport)
    async def security_report(request: Request, response: Response, from_: FromQ = None, to: ToQ = None,
                              service: str | None = None) -> SecurityReport:
        """데이터 보안 화면. 들어온 요청 단위로, 이번 기간과 직전 같은 길이 기간을 함께 읽는다."""
        a = an(request)
        start, end = window(from_, to, 24 * HOUR_US)
        cur = await a.search(service=service, start_us=start, end_us=end, limit=SORT_SCAN_LIMIT)
        status = a.jaeger
        if start <= ALL_FROM:  # 전체 기간: 직전 기간이 없다
            start, prev = fit_all(start, end, cur), []
        else:
            prev = await a.search(service=service, start_us=start - (end - start), end_us=start, limit=SORT_SCAN_LIMIT)
        response.headers["X-Jaeger-Status"] = status
        seen: set[str] = set()
        traces = [t for t in cur + prev if not (t.trace_id in seen or seen.add(t.trace_id))
                  and is_user_trace(t)]
        out = report(traces, start, end, a.internal, os.getenv("TRACE_CONTENT_ENABLED", "").lower() == "true")
        services = [s for s in await a.store.services() if s != "tracer-selftest"]
        return out.model_copy(update={"services": services, "limited": len(cur) >= SORT_SCAN_LIMIT})

    @r.get("/api/threads", response_model=list[ThreadSummary])
    async def threads(request: Request, response: Response, from_: FromQ = None, to: ToQ = None,
                      q: str | None = None, bp: BaselineQ = DEFAULT_BASELINE) -> list[ThreadSummary]:
        a = an(request)
        start, end = window(from_, to, 24 * HOUR_US)
        traces = await a.search(start_us=start, end_us=end, limit=1000)
        response.headers["X-Jaeger-Status"] = a.jaeger
        rooms: dict[str, list[Trace]] = defaultdict(list)
        for t in traces:
            if (room := chatroom_of(t)) is not None:
                rooms[room].append(t)
        if q:
            needle = q.lower()
            rooms = {r: ts for r, ts in rooms.items()
                     if needle in r.lower() or any(needle in (query_of(t) or "").lower() for t in ts)}
        causes = await a.causes_for([t for ts in rooms.values() for t in ts], bp)
        out = []
        for room, ts in rooms.items():
            ts.sort(key=lambda t: t.start_us)
            rule_ids: Counter[str] = Counter(c.rule_id for t in ts for c in causes[t.trace_id])
            out.append(ThreadSummary(
                chatroom_id=room, requests=len(ts), first_us=ts[0].start_us, last_us=max(t.end_us for t in ts),
                total_ms=round(sum(a.total_ms(t) for t in ts), 3),
                tokens_in=sum(_tokens(t, "gen_ai.usage.input_tokens") for t in ts),
                tokens_out=sum(_tokens(t, "gen_ai.usage.output_tokens") for t in ts),
                errors=sum(any(s.error for s in t.spans) and not is_cancelled(t) for t in ts),
                causes=[r for r, _ in rule_ids.most_common()],
                last_query_preview=preview(next((q_ for t in reversed(ts) if (q_ := query_of(t))), None), 80),
            ))
        return sorted(out, key=lambda r: -r.last_us)

    @r.get("/api/threads/{chatroom_id}", response_model=Thread)
    async def thread(request: Request, chatroom_id: str, from_: FromQ = None, to: ToQ = None,
                     bp: BaselineQ = DEFAULT_BASELINE) -> Thread:
        a = an(request)
        start, end = window(from_, to, 24 * HOUR_US)
        ts = sorted((t for t in await a.search(start_us=start, end_us=end, limit=1000) if chatroom_of(t) == chatroom_id),
                    key=lambda t: t.start_us)
        causes = await a.causes_for(ts, bp)
        return Thread(chatroom_id=chatroom_id, requests=[ThreadRequest(
            trace_id=t.trace_id, started_us=t.start_us, query=query_of(t), answer_preview=preview(answer_of(t), 200),
            total_ms=a.total_ms(t), tokens_in=_tokens(t, "gen_ai.usage.input_tokens"),
            tokens_out=_tokens(t, "gen_ai.usage.output_tokens"),
            causes=list(dict.fromkeys(c.rule_id for c in causes[t.trace_id])),
            error=any(s.error for s in t.spans) and not is_cancelled(t),
        ) for t in ts])

    @r.get("/api/service-map", response_model=ServiceMap)
    async def service_map(request: Request, response: Response, from_: FromQ = None, to: ToQ = None,
                          route: Annotated[str | None, Query(description="이 주소를 거친 요청만으로 그린다")] = None,
                          node: Annotated[str | None, Query(description="route 를 이 카드로 들어온 것으로 한정")] = None,
                          bp: BaselineQ = DEFAULT_BASELINE) -> ServiceMap:
        a = an(request)
        start, end = window(from_, to, HOUR_US)
        # 하나 더 읽어 봐야 「딱 한도만큼」과 「한도를 넘어 잘림」을 가를 수 있다. 결과는 최근 것부터 온다
        traces = await a.search(start_us=start, end_us=end, limit=MAP_LIMIT + 1)
        limited, traces = len(traces) > MAP_LIMIT, traces[:MAP_LIMIT]
        response.headers["X-Jaeger-Status"] = a.jaeger
        m = build_service_map(traces, await a.causes_for(traces, bp), a.internal, route=route, route_node=node)
        m = m.model_copy(update={"limited": limited, "limit": MAP_LIMIT})
        if start <= ALL_FROM:  # 전체 기간: 직전 기간이 없다
            return m
        prev = await a.search(start_us=start - (end - start), end_us=start, limit=MAP_LIMIT)
        return with_prev(m, build_service_map(prev, {}, a.internal, route=route, route_node=node) if prev else None)

    @r.post("/api/compare", response_model=list[CompareRow])
    async def compare_traces(request: Request, body: CompareRequest) -> list[CompareRow]:
        a = an(request)
        ids = [tid for tid in dict.fromkeys(body.trace_ids[:50]) if TRACE_ID.fullmatch(tid)]
        traces = [t for tid in ids if (t := await a.get(tid)) is not None]
        return compare(traces)

    @r.get("/api/stats/spans", response_model=list[SpanStat])
    async def span_stats(request: Request, name: str | None = None, model: str | None = None,
                         service: str | None = None, from_: FromQ = None, to: ToQ = None,
                         raw: Annotated[bool, Query(description="SSE 내부 구간(http send/receive)까지")] = False,
                         bp: BaselineQ = DEFAULT_BASELINE) -> list[SpanStat]:
        a = an(request)
        # 기간: from/to 를 주면 그 기간(현황의 구간 표. 화면이 늘 덧붙이는 평소 기준 값은 쓰지 않고 요약과 같은 상한·나누기 없음),
        # 없으면 baseline_*, 둘 다 없으면 기본 168시간
        group, max_traces = bp.group, bp.max_traces
        if from_ is not None or to is not None:
            start, end = window(from_, to, DEFAULT_WINDOW_HOURS * HOUR_US)
            group, max_traces = (), 1000
        elif bp.from_us is not None:
            start, end = bp.from_us, bp.to_us
        else:
            end = a.now_us()
            start = end - (bp.window_hours or DEFAULT_WINDOW_HOURS) * HOUR_US
        traces = await a.search(service=service, start_us=start, end_us=end,
                                      limit=max_traces)
        groups: dict[tuple[str, str, str | None, str | None, str | None], list[Span]] = defaultdict(list)
        cancelled_spans: set[str] = set()
        traces = [t for t in traces if not t.in_progress]  # 진행 중 요청은 집계에서 뺀다
        for t in traces:
            if is_cancelled(t):
                cancelled_spans.update(s.span_id for s in t.spans)
            route = route_of(t) if "route" in group else None
            for s in t.spans:
                m = model_of(s) if is_llm(s) else None
                if s.incomplete or (not raw and is_asgi_internal(s)) or (name and not s.name.startswith(name)) \
                        or (model and m != model) or (service and s.service != service):
                    continue
                ext = span_group_values(s, None)["file_ext"] if "file_ext" in group else None
                groups[(s.name, s.service, m, route, ext)].append(s)
        out = []
        for (n, svc, m, route, ext), spans in groups.items():
            ds = [s.duration_us / 1000 for s in spans]
            tps = [v for s in spans if (v := gen_tps(s))] if m else []
            out.append(SpanStat(name=n, service=svc, model=m, route=route, file_ext=ext, count=len(ds), p50_ms=round(percentile(ds, 0.5), 1),
                                p90_ms=round(percentile(ds, 0.9), 1),
                                error_ratio=round(sum(s.error and s.span_id not in cancelled_spans
                                                      for s in spans) / len(spans), 4),
                                tps_p50=round(percentile(tps, 0.5), 1) if tps else None))
        return sorted(out, key=lambda s: -s.count)

    @r.get("/api/stats/spans/distribution", response_model=SpanDistribution)
    async def span_distribution(request: Request, name: str, service: str | None = None, model: str | None = None,
                                trace_id: Annotated[str | None, Query(description="보고 있는 요청: 비교 조건 값을 여기서 정하고 표본에서 뺀다")] = None,
                                bp: BaselineQ = DEFAULT_BASELINE) -> SpanDistribution:
        """같은 이름 구간의 시간 분포. 표본은 평소 값처럼 실패(오류·4xx/5xx)·진행 중·중단된 요청을 뺀다."""
        a = an(request)
        target: dict[str, str] = {}  # 비교 조건 중 값이 정해진 것만 적용한다
        if trace_id is not None:
            t = await _get(a, trace_id)
            ref = min((s for s in t.spans if s.name == name), key=lambda s: s.start_us, default=None)
            vals = span_group_values(ref, route_of(t)) if ref else {"route": route_of(t)}
            target = {g: v for g in bp.group if (v := vals.get(g)) is not None}
        if bp.from_us is not None:
            start, end = bp.from_us, bp.to_us
        else:
            end = a.now_us()
            start = end - (bp.window_hours or DEFAULT_WINDOW_HOURS) * HOUR_US
        ds = []
        for t in await a.search(service=service, start_us=start, end_us=end, limit=bp.max_traces):
            if t.in_progress or t.trace_id == trace_id or is_cancelled(t):
                continue
            route = route_of(t) if "route" in target else None
            for s in t.spans:
                if s.name != name or http_failed(s) or s.in_progress or s.incomplete or is_asgi_internal(s) \
                        or (service and s.service != service) or (model and not (is_llm(s) and model_of(s) == model)):
                    continue
                vals = span_group_values(s, route)
                if all(vals[g] == v for g, v in target.items()):
                    ds.append(s.duration_us / 1000)
        conds = [GROUP_LABELS[g] for g in GROUPS if g in target or (g == "model" and model)]
        basis = " · ".join([window_label(bp), *conds, f"{len(ds)}건"])
        if not ds:
            return SpanDistribution(name=name, count=0, p50_ms=None, p90_ms=None, min_ms=None, max_ms=None, bins=[],
                                    basis=basis, note="비교할 기록이 없습니다")
        return SpanDistribution(name=name, count=len(ds), p50_ms=round(percentile(ds, 0.5), 1),
                                p90_ms=round(percentile(ds, 0.9), 1), min_ms=round(min(ds), 1),
                                max_ms=round(max(ds), 1), bins=dist_bins(ds), basis=basis, note=None)

    @r.get("/api/metrics/llm", response_model=list[MetricPoint])
    async def llm_metrics(request: Request, from_: FromQ = None, to: ToQ = None) -> list[MetricPoint]:
        a = an(request)
        start, end = window(from_, to, HOUR_US)
        if a.collector:
            return a.collector.query(start, end)
        traces = await a.search(start_us=start, end_us=end, limit=500)
        if not traces:
            return []
        return a.metrics_for(traces, fit_all(start, end, traces), end)

    @r.get("/api/overview", response_model=Overview)
    async def overview(request: Request, from_: FromQ = None, to: ToQ = None,
                       bp: BaselineQ = DEFAULT_BASELINE) -> Overview:
        a = an(request)
        start, end = window(from_, to, 24 * HOUR_US)
        # 요청 목록과 같이 사용자가 보낸 요청만 센다(서버 기동·페이지 로드·OPTIONS 만 있는 추적 제외)
        traces = [t for t in await a.search(start_us=start, end_us=end, limit=1000) if not t.in_progress and is_user_trace(t)]
        causes = await a.causes_for(traces, bp)
        rule_counts: Counter[str] = Counter()
        for cs in causes.values():
            rule_counts.update({c.rule_id for c in cs})  # 요청당 규칙 1번씩
        # 서비스·가상 노드(사내 모델·ES 등)별: 그 노드로 들어온 첫 span 의 시간, 요청 단위 오류율
        dur: dict[str, list[float]] = defaultdict(list)
        kinds: dict[str, str] = {}
        touched: Counter[str] = Counter()
        errored: Counter[str] = Counter()
        for t in traces:
            node_of = {s.span_id: _node(s, a.internal) for s in t.spans}
            seen, errs = set(), set()
            cancelled = is_cancelled(t)
            for s in t.spans:
                n, k = node_of[s.span_id]
                kinds[n] = k
                seen.add(n)
                if s.error and not cancelled:
                    errs.add(n)
                parent = node_of.get(s.parent_id or "")
                if parent is None or parent[0] != n:
                    dur[n].append(s.duration_us / 1000)
            touched.update(seen)
            errored.update(errs)
        services = [ServiceStat(name=n, kind=kinds[n], requests=touched[n], p50_ms=round(percentile(dur[n], 0.5), 1),
                                p90_ms=round(percentile(dur[n], 0.9), 1),
                                error_rate=round(errored[n] / touched[n], 4)) for n in touched if dur[n]]
        n_req = len(traces)
        n_err = sum(any(s.error for s in t.spans) and not is_cancelled(t) for t in traces)
        totals = [t.response_ms for t in traces]
        prev = [] if start <= ALL_FROM else [  # 전체 기간: 직전 기간이 없다
            t for t in await a.search(start_us=start - (end - start), end_us=start, limit=1000) if not t.in_progress and is_user_trace(t)]
        prev_totals = [t.response_ms for t in prev]
        return Overview(
            requests=n_req, error_requests=n_err, error_ratio=round(n_err / n_req, 4) if n_req else 0.0,
            p50_ms=round(percentile(totals, 0.5), 1) if totals else None,
            p90_ms=round(percentile(totals, 0.9), 1) if totals else None,
            p90_prev_ms=round(percentile(prev_totals, 0.9), 1) if prev_totals else None,
            cause_ratio=round(sum(bool(c) for c in causes.values()) / n_req, 4) if n_req else 0.0,
            rule_counts=dict(rule_counts.most_common()), services=sorted(services, key=lambda s: -s.requests),
            error_groups=len(group_errors(traces, causes)), jaeger=a.jaeger_ok, metrics_source=a.metrics_source,
            baseline=baseline_info(await a.baseline(bp)),
        )

    return r


__all__ = ["Analyzer", "Event", "build_router"]
