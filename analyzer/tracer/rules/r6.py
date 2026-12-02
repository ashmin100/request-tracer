"""R6 답 되돌림: 도구 호출 없는 메인 LLM 이 연달아 2번 이상 + 되돌림(guard.retry)."""

from tracer.model import Span, Trace
from tracer.rules.base import Cause, RuleContext
from tracer.spans import fmt_s, is_llm, is_tool, layer, num

RULE_ID = "R6"


def _called_tools(t: Trace, s: Span, nxt: Span | None) -> bool:
    reasons = s.attrs.get("gen_ai.response.finish_reasons")
    if reasons is not None and "tool_calls" in str(reasons):
        return True
    until = nxt.start_us if nxt else t.end_us
    return any(is_tool(x) and s.end_us <= x.start_us <= until and layer(t, x) == "main" for x in t.spans)


def check(ctx: RuleContext) -> list[Cause]:
    t = ctx.trace
    mains = sorted((s for s in t.spans if is_llm(s) and layer(t, s) == "main"), key=lambda s: s.start_us)
    streak: list[Span] = []
    best: list[Span] = []
    for i, s in enumerate(mains):
        nxt = mains[i + 1] if i + 1 < len(mains) else None
        if _called_tools(t, s, nxt):
            streak = []
            continue
        streak.append(s)
        if len(streak) > len(best):
            best = list(streak)
    if len(best) < ctx.cfg["min_streak"]:
        return []
    retry_events = [s for s in best for e in s.events if e.name == "guard.retry"]
    retries = max(len(retry_events), int(max((num(s, "app.guard.retry_count") or 0 for s in t.spans), default=0)))
    if retries <= 0:
        return []
    wasted_s = sum(s.duration_us for s in best[:-1]) / 1e6
    target = retry_events[0] if retry_events else best[1]
    return [ctx.cause(RULE_ID, target.span_id, f"답변 근거 확인이 답을 {retries}번 되돌림 (+{fmt_s(wasted_s)})",
                      retries=retries, llm_calls=len(best), extra_s=round(wasted_s, 2),
                      span_ids=[s.span_id for s in best])]
