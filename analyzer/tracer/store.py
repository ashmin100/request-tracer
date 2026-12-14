"""조회 모듈. analyzer 에서 저장소(Jaeger)를 아는 곳은 여기 하나다.

Jaeger 2.23.0 의 api_v3(HTTP JSON, OTLP 형식)를 쓴다. 예전 경로(/api/traces, /api/services)는
이 버전에서 404 다. Jaeger 가 꺼져 있거나 응답이 깨졌으면 예외 대신 빈 결과를 주고 경고 1줄을 남긴다.
"""

from __future__ import annotations

import logging
import os
import time
from collections import defaultdict
from datetime import datetime, timezone
from typing import Any, Protocol

import httpx

from tracer.model import Event, Span, Trace

log = logging.getLogger(__name__)

ERROR_MESSAGE_MAX = 500
DEFAULT_WINDOW_US = 3600 * 1_000_000
# Jaeger 자신이 남기는 trace 는 분석 대상이 아니다
_SELF_SERVICES = {"jaeger", "jaeger-all-in-one", "jaeger-query"}
_KINDS = {0: "internal", 1: "internal", 2: "server", 3: "client", 4: "producer", 5: "consumer"}


class TraceStore(Protocol):
    async def get(self, trace_id: str) -> Trace | None: ...

    async def search(
        self,
        service: str | None = None,
        start_us: int | None = None,
        end_us: int | None = None,
        min_duration_us: int | None = None,
        error_only: bool = False,
        limit: int = 100,
    ) -> list[Trace]: ...

    async def services(self) -> list[str]: ...


def _value(v: dict[str, Any]) -> Any:
    """OTLP AnyValue. intValue 는 JSON 에서 문자열로 온다."""
    if "stringValue" in v:
        return v["stringValue"]
    if "intValue" in v:
        return int(v["intValue"])
    if "doubleValue" in v:
        return float(v["doubleValue"])
    if "boolValue" in v:
        return bool(v["boolValue"])
    if "arrayValue" in v:
        return [_value(x) for x in (v["arrayValue"] or {}).get("values") or []]
    if "kvlistValue" in v:
        return _attrs((v["kvlistValue"] or {}).get("values"))
    return None


def _attrs(items: list[dict[str, Any]] | None) -> dict[str, Any]:
    return {a["key"]: _value(a.get("value") or {}) for a in items or [] if "key" in a}


def _kind(k: Any) -> str:
    if isinstance(k, int):
        return _KINDS.get(k, "internal")
    return str(k or "internal").removeprefix("SPAN_KIND_").lower().replace("unspecified", "internal")


def _is_error(status: dict[str, Any]) -> bool:
    return status.get("code") in (2, "STATUS_CODE_ERROR")


def _parse_span(raw: dict[str, Any], service: str, version: str | None = None) -> Span:
    attrs = _attrs(raw.get("attributes"))
    events = [
        Event(name=e.get("name", ""), ts_us=int(e["timeUnixNano"]) // 1000, attrs=_attrs(e.get("attributes")))
        for e in raw.get("events") or []
    ]
    status = raw.get("status") or {}
    error = _is_error(status)
    message = None
    if error:
        exc = next((e for e in events if e.name == "exception"), None)
        exc_attrs = exc.attrs if exc else {}
        message = (
            status.get("message")
            or exc_attrs.get("exception.message")
            or exc_attrs.get("exception.type")
            or attrs.get("error.type")
        )
    start = int(raw["startTimeUnixNano"]) // 1000
    end = int(raw["endTimeUnixNano"]) // 1000
    return Span(
        span_id=raw["spanId"],
        parent_id=raw.get("parentSpanId") or None,
        trace_id=raw["traceId"],
        name=raw["name"],
        service=service,
        kind=_kind(raw.get("kind")),
        start_us=start,
        duration_us=max(end - start, 0),
        attrs=attrs,
        events=events,
        error=error,
        error_message=str(message)[:ERROR_MESSAGE_MAX] if message not in (None, "") else None,
        version=version,
    )


def _status_code(s: Span) -> str:
    return str(s.attrs.get("http.response.status_code", s.attrs.get("http.status_code", "")))


def _is_lookup_not_found(s: Span) -> bool:
    """DB 에서 키로 찾거나(get) 있는지 확인(exists)한 결과가 404. 호출한 쪽이 '없으면 만든다'로 받는 정상 답이다.
    OTel 규약은 나가는 호출의 4xx 를 오류로 표시하지만, 이 경우까지 오류로 세면 정상 요청이 오류·오류 연쇄로 보인다."""
    system = s.attrs.get("db.system.name", s.attrs.get("db.system"))
    op = str(s.attrs.get("db.operation.name", s.attrs.get("db.operation", "")))
    lookup = op in ("get", "get_source") or op.rsplit(".", 1)[-1].startswith("exists")
    missing_index = "index_not_found" in (s.error_message or "")  # 인덱스 자체가 없으면 실제 오류다
    return system is not None and lookup and _status_code(s) == "404" and not missing_index


def _clear_not_found(spans: list[Span]) -> list[Span]:
    """위 경우와, 그 바로 아래에서 같은 404 를 받은 전송(HTTP) 구간을 오류에서 뺀다. 원본 기록은 바꾸지 않는다.
    클라이언트에 따라 DB 구간에는 오류 표시가 없고 아래 HTTP 구간에만 있을 수 있어, DB 구간의 오류 여부는 보지 않는다."""
    cleared = {s.span_id for s in spans if _is_lookup_not_found(s)}
    return [
        s.model_copy(update={"error": False, "error_message": None})
        if s.span_id in cleared
        or (s.error and s.parent_id in cleared and s.kind == "client" and _status_code(s) == "404")
        else s
        for s in spans
    ]


def _align_browser_clock(spans: list[Span], browser_ids: set[str]) -> list[Span]:
    """브라우저(사용자 PC) 시계는 서버와 어긋날 수 있다. 브라우저가 부른 호출 안에 서버 처리 구간이 들어가도록
    그 요청의 브라우저 구간 전체를 같은 양만큼 옮긴다. 서버 구간은 NTP 로 맞춘다고 보고 건드리지 않는다.
    옮긴 양은 app.clock_shift_ms 로 남긴다."""
    by_id = {s.span_id: s for s in spans}
    shift = 0
    for c in sorted(spans, key=lambda s: s.start_us):
        p = by_id.get(c.parent_id or "")
        if c.span_id in browser_ids or p is None or p.span_id not in browser_ids:
            continue
        if c.duration_us <= p.duration_us:  # 서버 처리를 브라우저 호출 한가운데에 둔다
            if not (p.start_us <= c.start_us and c.end_us <= p.end_us):
                shift = c.start_us - p.start_us - (p.duration_us - c.duration_us) // 2
        elif not p.start_us <= c.start_us <= p.end_us:  # 응답을 다 받기 전에 끝난 호출은 시작만 맞춘다
            shift = c.start_us - p.start_us
        break
    if not shift:
        return spans
    return [
        s.model_copy(update={
            "start_us": s.start_us + shift,
            "events": [e.model_copy(update={"ts_us": e.ts_us + shift}) for e in s.events],
            "attrs": {**s.attrs, "app.clock_shift_ms": round(shift / 1000, 1)},
        }) if s.span_id in browser_ids else s
        for s in spans
    ]


def parse_otlp_traces(body: dict[str, Any] | None) -> list[Trace]:
    """api_v3 응답(`result.resourceSpans`)을 trace 별로 묶는다. 깨진 span 은 건너뛴다."""
    result = (body or {}).get("result") or {}
    by_trace: dict[str, list[Span]] = defaultdict(list)
    browser_ids: set[str] = set()
    for rs in result.get("resourceSpans") or []:
        res = _attrs((rs.get("resource") or {}).get("attributes"))
        service = res.get("service.name", "unknown")
        version = str(res["service.version"]) if res.get("service.version") not in (None, "") else None
        browser = res.get("telemetry.sdk.language") == "webjs"  # OTel 브라우저 SDK 의 표준 값
        for ss in rs.get("scopeSpans") or []:
            for raw in ss.get("spans") or []:
                try:
                    s = _parse_span(raw, str(service), version)
                except (KeyError, TypeError, ValueError):
                    log.debug("깨진 span 건너뜀: %s", raw.get("spanId"))
                    continue
                by_trace[s.trace_id].append(s)
                if browser:
                    browser_ids.add(s.span_id)
    return [Trace(trace_id=tid, spans=sorted(_align_browser_clock(_clear_not_found(spans), browser_ids),
                                             key=lambda s: s.start_us))
            for tid, spans in by_trace.items()]


def _rfc3339(ts_us: int) -> str:
    dt = datetime.fromtimestamp(ts_us / 1e6, tz=timezone.utc)
    frac = f".{ts_us % 1_000_000:06d}" if ts_us % 1_000_000 else ""
    return dt.strftime("%Y-%m-%dT%H:%M:%S") + frac + "Z"


class JaegerTraceStore:
    def __init__(
        self,
        base_url: str | None = None,
        timeout: float = 5.0,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self.base_url = (base_url or os.getenv("JAEGER_QUERY_URL", "http://127.0.0.1:16686")).rstrip("/")
        self._client = httpx.AsyncClient(base_url=self.base_url, timeout=timeout, transport=transport)
        self.last_ok: bool | None = None  # 마지막 호출이 Jaeger 에 닿았는지(화면의 "수집 중" 표시용)
        # ok | partial(서비스별 조회 중 일부만 실패) | down. 마지막 조회 기준
        self.status: str | None = None

    async def aclose(self) -> None:
        await self._client.aclose()

    async def _get_json(self, path: str, params: dict[str, Any] | None = None) -> dict[str, Any] | None:
        try:
            resp = await self._client.get(path, params=params)
            if resp.status_code == 404:  # v3 는 결과가 없을 때도 404 를 준다
                self.last_ok = True
                self.status = "ok"
                return None
            resp.raise_for_status()
            body = resp.json()
        except (httpx.HTTPError, ValueError) as exc:
            self.last_ok = False
            self.status = "down"
            log.warning("Jaeger 조회 실패 %s%s: %s", self.base_url, path, exc)
            return None
        self.last_ok = True
        self.status = "ok"
        return body if isinstance(body, dict) else None

    async def services(self) -> list[str]:
        body = await self._get_json("/api/v3/services")
        return [s for s in (body or {}).get("services") or [] if s not in _SELF_SERVICES]

    async def get(self, trace_id: str) -> Trace | None:
        traces = parse_otlp_traces(await self._get_json(f"/api/v3/traces/{trace_id}"))
        return next((t for t in traces if t.trace_id == trace_id and t.spans), None)

    async def search(
        self,
        service: str | None = None,
        start_us: int | None = None,
        end_us: int | None = None,
        min_duration_us: int | None = None,
        error_only: bool = False,
        limit: int = 100,
    ) -> list[Trace]:
        end = end_us or int(time.time() * 1e6) + 60_000_000
        start = start_us or end - DEFAULT_WINDOW_US
        params: dict[str, Any] = {
            "query.start_time_min": _rfc3339(start),
            "query.start_time_max": _rfc3339(end),
            # 오류만 볼 때는 Jaeger 쪽 거르기 대신 여기서 거르므로 넉넉히 받는다
            "query.search_depth": limit * 3 if error_only else limit,
        }
        if min_duration_us:
            params["query.duration_min"] = f"{min_duration_us}us"
        # 서비스 없이 한 번에 찾으면 Jaeger 가 자기 조회 요청으로 남긴 trace(service=jaeger)가
        # 개수 제한을 다 채운다. 그래서 서비스마다 따로 찾아 trace_id 로 합친다
        found: dict[str, Trace] = {}
        services = [service] if service else await self.services()
        failed = 0
        for svc in services:
            body = await self._get_json("/api/v3/traces", {**params, "query.service_name": svc})
            failed += self.last_ok is False
            for t in parse_otlp_traces(body):
                if len(t.spans) > len(found[t.trace_id].spans if t.trace_id in found else []):
                    found[t.trace_id] = t
        # 뒤 조회가 성공해도 앞 실패를 덮지 않는다: 하나라도 실패하면 부분 결과다
        if services and failed == len(services):
            self.last_ok, self.status = False, "down"
        elif failed:
            self.last_ok, self.status = True, "partial"
        traces = list(found.values())
        if error_only:
            traces = [t for t in traces if any(s.error for s in t.spans)]
        return sorted(traces, key=lambda t: t.start_us, reverse=True)[:limit]
