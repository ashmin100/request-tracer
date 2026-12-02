"""사내 모델 서버(vLLM) 처리 중·대기 요청 수.

VLLM_METRICS_URL 이 있으면 Prometheus 텍스트를 5초마다 긁어 메모리에 둔다.
없으면 trace 안의 동시 LLM span 수로 근사한다(source="trace_estimate"):
시작 ~ 첫 토큰 사이는 대기, 첫 토큰 ~ 끝은 처리 중. 첫 토큰을 모르면 처리 중으로 센다.
"""

from __future__ import annotations

import asyncio
import logging
import re
import time
from bisect import bisect_left, bisect_right
from collections import deque

import httpx

from tracer.model import MetricPoint, Trace
from tracer.security import provider
from tracer.spans import is_llm, ttft_ms

log = logging.getLogger(__name__)

__all__ = ["LlmIntervals", "MetricPoint", "MetricsCollector", "estimate_from_traces", "parse_prometheus"]

_LINE = re.compile(r"^(vllm:num_requests_(?:running|waiting))(?:\{[^}]*\})?\s+(\S+)")


def parse_prometheus(body: str) -> tuple[float | None, float | None]:
    sums: dict[str, float] = {}
    for line in body.splitlines():
        m = _LINE.match(line)
        if m:
            try:
                sums[m.group(1)] = sums.get(m.group(1), 0.0) + float(m.group(2))
            except ValueError:
                continue
    return sums.get("vllm:num_requests_running"), sums.get("vllm:num_requests_waiting")


class MetricsCollector:
    def __init__(self, url: str, interval_s: float = 5.0, keep: int = 4320,
                 transport: httpx.AsyncBaseTransport | None = None) -> None:
        self.url = url
        self.interval_s = interval_s
        self.points: deque[MetricPoint] = deque(maxlen=keep)  # 5초 간격 6시간
        self._client = httpx.AsyncClient(timeout=3.0, transport=transport)
        self._task: asyncio.Task | None = None
        self._warned = False

    async def scrape_once(self, now_us: int | None = None) -> None:
        try:
            resp = await self._client.get(self.url)
            resp.raise_for_status()
            running, waiting = parse_prometheus(resp.text)
        except httpx.HTTPError as exc:
            if not self._warned:  # 꺼져 있는 동안 5초마다 쌓이지 않게 한 번만
                log.warning("모델 서버 지표 수집 실패 %s: %s", self.url, exc)
                self._warned = True
            return
        self._warned = False
        if running is None and waiting is None:
            return
        self.points.append(MetricPoint(ts_us=now_us or int(time.time() * 1e6), running=running or 0.0,
                                       waiting=waiting or 0.0, source="vllm"))

    async def _loop(self) -> None:
        while True:
            await self.scrape_once()
            await asyncio.sleep(self.interval_s)

    def start(self) -> None:
        if self._task is None:
            self._task = asyncio.create_task(self._loop())

    async def stop(self) -> None:
        if self._task:
            self._task.cancel()
        await self._client.aclose()

    def query(self, start_us: int, end_us: int) -> list[MetricPoint]:
        return [p for p in self.points if start_us <= p.ts_us <= end_us]


class LlmIntervals:
    """LLM span 의 (시작, 첫 토큰, 끝) 목록. 한 번 만들어 여러 시간대 추정에 다시 쓴다."""

    def __init__(self, intervals: list[tuple[int, int, int]]) -> None:
        self.intervals = sorted(intervals)
        self.starts = [a for a, _, _ in self.intervals]
        self.max_len = max((b - a for a, _, b in self.intervals), default=0)

    @classmethod
    def from_traces(cls, traces: list[Trace], internal_providers: set[str] | None = None) -> LlmIntervals:
        """사내 모델로 간(제공자 기록이 없는 것 포함) LLM span 만."""
        intervals = []
        seen = set()
        for t in traces:
            for s in t.spans:
                if not is_llm(s) or s.span_id in seen:
                    continue
                p = provider(s)
                if internal_providers is not None and p is not None and p not in internal_providers:
                    continue
                seen.add(s.span_id)
                ttft = ttft_ms(s)
                first = s.start_us + int(ttft * 1000) if ttft is not None and ttft >= 0 else s.start_us
                intervals.append((s.start_us, min(first, s.end_us), s.end_us))
        return cls(intervals)

    def estimate(self, start_us: int, end_us: int, step_us: int = 5_000_000) -> list[MetricPoint]:
        # 이 시간대와 겹칠 수 있는 구간만: 시작이 (start - 가장 긴 구간) 이상, end 이하
        lo = bisect_left(self.starts, start_us - self.max_len)
        hi = bisect_right(self.starts, end_us)
        near = self.intervals[lo:hi]
        step = max(step_us, 1)
        out = []
        ts = start_us
        while ts <= end_us:
            running = sum(1 for a, f, b in near if f <= ts < b)
            waiting = sum(1 for a, f, b in near if a <= ts < f)
            out.append(MetricPoint(ts_us=ts, running=running, waiting=waiting, source="trace_estimate"))
            ts += step
        return out


def estimate_from_traces(
    traces: list[Trace], start_us: int, end_us: int, step_us: int = 5_000_000,
    internal_providers: set[str] | None = None,
) -> list[MetricPoint]:
    """사내 모델로 간(제공자 기록이 없는 것 포함) LLM span 으로 시각별 처리 중·대기 수를 근사."""
    return LlmIntervals.from_traces(traces, internal_providers).estimate(start_us, end_us, step_us)
