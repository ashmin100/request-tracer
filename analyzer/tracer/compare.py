"""회차 비교. trace 여러 개를 행으로, span 종류별 구간 시간 합(ms)을 열로."""

from __future__ import annotations

from pydantic import BaseModel

from tracer.model import Span, Trace
from tracer.spans import is_llm, is_parse, layer


class CompareRow(BaseModel):
    trace_id: str
    started_us: int
    total_ms: float
    segments: dict[str, float]


SEGMENTS = ["준비", "파싱", "도구 안 LLM", "ES 저장", "메인 LLM", "답 붙잡기"]


def segment_of(t: Trace, s: Span) -> str | None:
    if s.name == "agent.prepare":
        return "준비"
    if is_parse(s):
        return "파싱"
    if is_llm(s):
        return "도구 안 LLM" if layer(t, s) == "in_tool" else "메인 LLM"
    if s.name == "es.write":
        return "ES 저장"
    if s.name == "stream.hold":
        return "답 붙잡기"
    return None


def compare(traces: list[Trace]) -> list[CompareRow]:
    rows = []
    for t in sorted(traces, key=lambda t: t.start_us):
        seg = dict.fromkeys(SEGMENTS, 0.0)
        for s in t.spans:
            k = segment_of(t, s)
            if k:
                seg[k] += s.duration_us / 1000
        rows.append(CompareRow(trace_id=t.trace_id, started_us=t.start_us, total_ms=t.response_ms,
                               segments={k: round(v, 1) for k, v in seg.items()}))
    return rows
