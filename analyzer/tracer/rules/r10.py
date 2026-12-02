"""R10 에이전트 준비 지연: agent.prepare 가 같은 서비스 평소 중앙값의 5배 이상."""

from tracer.rules.base import Cause, RuleContext

RULE_ID = "R10"


def check(ctx: RuleContext) -> list[Cause]:
    out = []
    for s in ctx.trace.by_name("agent.prepare"):
        key = f"duration:{s.service}:{s.name}"
        lk = ctx.lookup(key, s, "duration:aichatter:agent.prepare")
        base, source = lk.value, lk.source
        ms = s.duration_us / 1000
        if not base or ms < base * ctx.cfg["ratio"]:
            continue
        out.append(ctx.cause(RULE_ID, s.span_id, f"에이전트 준비 {ms / 1000:.1f}초 (평소 {base / 1000:.1f}초)",
                             ms=round(ms), baseline_ms=round(base),
                             **ctx.baseline.evidence(lk)))
    return out
