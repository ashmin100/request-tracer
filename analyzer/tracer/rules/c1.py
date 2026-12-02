"""C1 느린 DB 쿼리: DB span ≥ 500ms 또는 평소 중앙값 5배."""

from tracer.rules.base import Cause, RuleContext
from tracer.spans import is_db, text

RULE_ID = "C1"


def check(ctx: RuleContext) -> list[Cause]:
    out = []
    for s in filter(is_db, ctx.trace.spans):
        ms = s.duration_us / 1000
        base, source = ctx.baseline.value(f"duration:{s.service}:{s.name}")
        rel = source == "data" and base and ms >= base * ctx.cfg["ratio"]
        if ms < ctx.cfg["abs_ms"] and not rel:
            continue
        usual = f", 평소 {base / 1000:.2f}초" if source == "data" else ""
        out.append(ctx.cause(RULE_ID, s.span_id, f"느린 DB 쿼리 {ms / 1000:.2f}초 ({text(s, 'db.system')}{usual})",
                             ms=round(ms, 1), baseline_ms=base, baseline_source=source,
                             db_system=text(s, "db.system"), operation=text(s, "db.operation")))
    return out
