"""C1 느린 DB 쿼리: DB span ≥ 500ms, 또는 100ms 이상이면서 평소 중앙값의 5배."""

from tracer.rules.base import Cause, RuleContext
from tracer.spans import duration_key, fmt_dur, is_db, text

RULE_ID = "C1"


def check(ctx: RuleContext) -> list[Cause]:
    out = []
    for s in filter(is_db, ctx.trace.spans):
        ms = s.duration_us / 1000
        key = duration_key(s)
        lk = ctx.lookup(key, s)
        base, source = lk.value, lk.source
        rel = source == "data" and base and ms >= ctx.cfg["min_ms"] and ms >= base * ctx.cfg["ratio"]
        if ms < ctx.cfg["abs_ms"] and not rel:
            continue
        usual = f", 평소 {fmt_dur(base / 1000)}" if source == "data" else ""
        out.append(ctx.cause(RULE_ID, s.span_id, f"느린 DB 쿼리 {fmt_dur(ms / 1000)} ({text(s, 'db.system')}{usual})",
                             ms=round(ms, 1), baseline_ms=base, **ctx.baseline.evidence(lk),
                             db_system=text(s, "db.system"), operation=text(s, "db.operation")))
    return out
