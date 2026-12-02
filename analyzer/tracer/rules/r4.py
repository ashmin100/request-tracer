"""R4 큰 파일 파싱: MB 당 평소의 3배 이상, 또는 절대 10초 이상."""

from tracer.rules.base import Cause, RuleContext
from tracer.spans import fmt_dur, is_parse, num, text

RULE_ID = "R4"
MB = 1024 * 1024


def check(ctx: RuleContext) -> list[Cause]:
    out = []
    for s in filter(is_parse, ctx.trace.spans):
        dur_s = s.duration_us / 1e6
        ext = text(s, "app.file.ext") or s.name.removeprefix("parse ")
        size = num(s, "app.file.bytes")
        mb = size / MB if size and size > 0 else None
        key = f"parse_s_per_mb:{ext}"
        lk = ctx.lookup(key, s, "parse_s_per_mb")
        base, source = lk.value, lk.source
        slow_abs = dur_s >= ctx.cfg["abs_s"]
        slow_rel = (
            mb is not None and base is not None and dur_s >= ctx.cfg["min_s"]
            and dur_s / mb >= base * ctx.cfg["ratio"]
        )
        if not (slow_abs or slow_rel):
            continue
        what = f"{mb:.1f}MB {ext}" if mb is not None else ext
        out.append(ctx.cause(RULE_ID, s.span_id, f"파싱 {fmt_dur(dur_s)} ({what})", seconds=round(dur_s, 2),
                             mb=round(mb, 2) if mb else None, ext=ext,
                             s_per_mb=round(dur_s / mb, 3) if mb else None,
                             baseline_s_per_mb=base, **ctx.baseline.evidence(lk)))
    return out
