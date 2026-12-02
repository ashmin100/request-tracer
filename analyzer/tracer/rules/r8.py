"""R8 도구 반복 실패: 한 요청에서 도구 오류 2번 이상 + 오류 시간 합이 요청의 30% 이상.

모델이 실패한 도구 대신 비슷한 도구로 바꿔 다시 시도하는 경우가 있어 도구 이름을 가리지 않고 합쳐 센다.
"""

from collections import Counter

from tracer.rules.base import Cause, RuleContext
from tracer.spans import fmt_dur, is_failed_tool, is_tool, tool_label, tool_name

RULE_ID = "R8"


def check(ctx: RuleContext) -> list[Cause]:
    t = ctx.trace
    total = t.end_us - t.start_us
    if total <= 0:
        return []
    spans = sorted((s for s in t.spans if is_tool(s) and is_failed_tool(s)), key=lambda s: s.start_us)
    spent = sum(s.duration_us for s in spans)
    if len(spans) < ctx.cfg["min_failures"] or spent / total < ctx.cfg["min_ratio"]:
        return []
    tools = Counter(tool_name(s) for s in spans)
    if len(tools) == 1:
        message = f"{tool_label(next(iter(tools)))} 도구 {len(spans)}회 실패에 {fmt_dur(spent / 1e6)}"
    else:
        per_tool = " · ".join(f"{tool_label(name)} {n}회" for name, n in tools.most_common())
        message = f"도구 {len(spans)}회 실패에 {fmt_dur(spent / 1e6)} ({per_tool})"
    return [ctx.cause(RULE_ID, spans[0].span_id, message, tool=tools.most_common(1)[0][0], tools=dict(tools),
                      failures=len(spans), seconds=round(spent / 1e6, 1), ratio=round(spent / total, 3),
                      span_ids=[s.span_id for s in spans])]
