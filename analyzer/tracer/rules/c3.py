"""C3 평소보다 느림: 같은 이름 span 의 최근 중앙값 대비 3배 이상(실제 표본이 있을 때만)."""

from tracer.rules.base import Cause, RuleContext

RULE_ID = "C3"


def check(ctx: RuleContext) -> list[Cause]:
    out = []
    for s in ctx.trace.spans:
        ms = s.duration_us / 1000
        base, source = ctx.baseline.value(f"duration:{s.service}:{s.name}")
        if source != "data" or not base or ms < ctx.cfg["min_ms"] or ms < base * ctx.cfg["ratio"]:
            continue
        out.append(ctx.cause(RULE_ID, s.span_id,
                             f"평소보다 느림: {s.name} {ms / 1000:.2f}초 (평소 {base / 1000:.2f}초의 {ms / base:.1f}배)",
                             ms=round(ms, 1), baseline_ms=round(base, 1), times=round(ms / base, 2)))
    return out
