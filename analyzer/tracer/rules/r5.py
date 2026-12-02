"""R5 답 붙잡기: 마지막 메인 LLM 끝 → 사용자에게 첫 조각 사이 ≥ 1초."""

from tracer.rules.base import Cause, RuleContext
from tracer.spans import fmt_dur, is_llm, layer

RULE_ID = "R5"


def check(ctx: RuleContext) -> list[Cause]:
    t = ctx.trace
    hold = max(t.by_name("stream.hold"), key=lambda s: s.duration_us, default=None)
    first_chunk = min(
        (e.ts_us for s in t.spans for e in s.events if e.name == "stream.first_chunk_to_user"), default=None
    )
    gap_s = None
    if first_chunk is not None:
        mains = [s for s in t.spans if is_llm(s) and layer(t, s) == "main" and s.start_us <= first_chunk]
        if mains:
            final = max(mains, key=lambda s: s.start_us)
            gap_s = (first_chunk - final.end_us) / 1e6
    elif hold is not None:
        gap_s = hold.duration_us / 1e6
    if gap_s is None or gap_s < ctx.cfg["min_gap_s"]:
        return []
    span_id = hold.span_id if hold else next(s.span_id for s in t.spans if any(
        e.name == "stream.first_chunk_to_user" for e in s.events))
    return [ctx.cause(RULE_ID, span_id, f"답 검증으로 {fmt_dur(gap_s)} 붙잡음", hold_s=round(gap_s, 2))]
