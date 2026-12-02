"""조회 모듈. analyzer 에서 저장소(Jaeger)를 아는 곳은 여기 하나다.

Jaeger 조회 API(HTTP JSON, `/api/traces`·`/api/services`)를 쓴다.
Jaeger 가 꺼져 있거나 응답이 깨졌으면 예외 대신 빈 결과를 주고 경고 1줄을 남긴다.
"""

from __future__ import annotations

import json
import logging
import os
from typing import Any, Protocol

import httpx

from tracer.model import Event, Span, Trace

log = logging.getLogger(__name__)

ERROR_MESSAGE_MAX = 500
# Jaeger 자신이 남기는 trace 는 분석 대상이 아니다
_SELF_SERVICES = {"jaeger", "jaeger-all-in-one", "jaeger-query"}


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


def _kv(items: list[dict[str, Any]] | None) -> dict[str, Any]:
    return {i["key"]: i.get("value") for i in items or [] if "key" in i}


def _truncate(msg: Any) -> str | None:
    if msg is None or msg == "":
        return None
    return str(msg)[:ERROR_MESSAGE_MAX]


def _parse_span(raw: dict[str, Any], services: dict[str, str]) -> Span:
    tags = _kv(raw.get("tags"))
    parent = next(
        (r["spanID"] for r in raw.get("references") or [] if r.get("refType") == "CHILD_OF"),
        None,
    )
    events = []
    for lg in raw.get("logs") or []:
        fields = _kv(lg.get("fields"))
        name = str(fields.pop("event", "log"))
        events.append(Event(name=name, ts_us=int(lg["timestamp"]), attrs=fields))
    status = str(tags.pop("otel.status_code", "")).upper()
    status_desc = tags.pop("otel.status_description", None)
    error_tag = tags.pop("error", False)
    error = status == "ERROR" or error_tag in (True, "true")
    message = status_desc
    if message is None:
        exc = next((e for e in events if e.name == "exception"), None)
        message = exc.attrs.get("exception.message") if exc else None
    kind = str(tags.pop("span.kind", "internal")).lower()
    return Span(
        span_id=raw["spanID"],
        parent_id=parent,
        trace_id=raw["traceID"],
        name=raw["operationName"],
        service=services.get(raw.get("processID", ""), "unknown"),
        kind=kind,
        start_us=int(raw["startTime"]),
        duration_us=int(raw["duration"]),
        attrs=tags,
        events=events,
        error=error,
        error_message=_truncate(message) if error else None,
    )


def parse_jaeger_trace(raw: dict[str, Any]) -> Trace:
    """Jaeger 조회 API 의 trace 1건(`data[i]`)을 Trace 로. 깨진 span 은 건너뛴다."""
    services = {pid: p.get("serviceName", "unknown") for pid, p in (raw.get("processes") or {}).items()}
    spans = []
    for s in raw.get("spans") or []:
        try:
            spans.append(_parse_span(s, services))
        except (KeyError, TypeError, ValueError):
            log.debug("깨진 span 건너뜀: %s", s.get("spanID"))
    return Trace(trace_id=raw.get("traceID", ""), spans=spans)


class JaegerTraceStore:
    def __init__(
        self,
        base_url: str | None = None,
        timeout: float = 5.0,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self.base_url = (base_url or os.getenv("JAEGER_QUERY_URL", "http://127.0.0.1:16686")).rstrip("/")
        self._timeout = timeout
        self._transport = transport
        self.last_ok: bool | None = None  # 마지막 호출이 Jaeger 에 닿았는지(화면의 "수집 중" 표시용)

    async def _get_json(self, path: str, params: dict[str, Any] | None = None) -> dict[str, Any] | None:
        try:
            async with httpx.AsyncClient(
                base_url=self.base_url, timeout=self._timeout, transport=self._transport
            ) as client:
                resp = await client.get(path, params=params)
            if resp.status_code == 404:
                self.last_ok = True
                return None
            resp.raise_for_status()
            body = resp.json()
            self.last_ok = True
            return body if isinstance(body, dict) else None
        except (httpx.HTTPError, ValueError) as exc:
            self.last_ok = False
            log.warning("Jaeger 조회 실패 %s%s: %s", self.base_url, path, exc)
            return None

    async def services(self) -> list[str]:
        body = await self._get_json("/api/services")
        data = (body or {}).get("data") or []
        return [s for s in data if s not in _SELF_SERVICES]

    async def get(self, trace_id: str) -> Trace | None:
        body = await self._get_json(f"/api/traces/{trace_id}")
        data = (body or {}).get("data") or []
        if not data:
            return None
        t = parse_jaeger_trace(data[0])
        return t if t.spans else None

    async def search(
        self,
        service: str | None = None,
        start_us: int | None = None,
        end_us: int | None = None,
        min_duration_us: int | None = None,
        error_only: bool = False,
        limit: int = 100,
    ) -> list[Trace]:
        services = [service] if service else await self.services()
        found: dict[str, Trace] = {}
        for svc in services:
            params: dict[str, Any] = {"service": svc, "limit": limit}
            if start_us is not None:
                params["start"] = start_us
            if end_us is not None:
                params["end"] = end_us
            if min_duration_us:
                params["minDuration"] = f"{min_duration_us}us"
            if error_only:
                params["tags"] = json.dumps({"error": "true"})
            body = await self._get_json("/api/traces", params)
            for raw in (body or {}).get("data") or []:
                t = parse_jaeger_trace(raw)
                # 서비스마다 같은 trace 가 다시 나올 수 있다. span 이 많은 쪽을 남긴다
                if t.spans and len(t.spans) > len(found.get(t.trace_id, Trace(trace_id="", spans=[])).spans):
                    found[t.trace_id] = t
        return sorted(found.values(), key=lambda t: t.start_us, reverse=True)[:limit]
