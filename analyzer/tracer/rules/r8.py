"""R8 도구 반복 실패: 같은 도구 오류 2번 이상 + 오류 시간 합이 요청의 30% 이상."""

from collections import defaultdict

from tracer.model import Span
from tracer.rules.base import Cause, RuleContext
from tracer.spans import fmt_dur, is_failed_tool, is_tool, tool_name

RULE_ID = "R8"


def check(ctx: RuleContext) -> list[Cause]:
    t = ctx.trace
    total = t.end_us - t.start_us
    if total <= 0:
        return []
    failed: dict[str, list[Span]] = defaultdict(list)
    for s in t.spans:
        if is_tool(s) and is_failed_tool(s):
            failed[tool_name(s)].append(s)
    out = []
    for name, spans in failed.items():
        spent = sum(s.duration_us for s in spans)
        if len(spans) < ctx.cfg["min_failures"] or spent / total < ctx.cfg["min_ratio"]:
            continue
        out.append(ctx.cause(RULE_ID, spans[0].span_id, f"{name} 도구 {len(spans)}회 실패에 {fmt_dur(spent / 1e6)}",
                             tool=name, failures=len(spans), seconds=round(spent / 1e6, 1),
                             ratio=round(spent / total, 3), span_ids=[s.span_id for s in spans]))
    return out
