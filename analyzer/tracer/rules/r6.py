"""R6 답 되돌림: 한 요청에 guard.retry(답변 근거 확인이 답을 버리고 모델을 다시 부름) 이벤트가 1개 이상.

늘어난 시간은 첫 되돌림 시각부터 agent.run 끝까지로 본다(agent.run 이 없으면 trace 끝까지).
"""

from tracer.rules.base import Cause, RuleContext
from tracer.spans import fmt_dur

RULE_ID = "R6"


def check(ctx: RuleContext) -> list[Cause]:
    t = ctx.trace
    retries = sorted(((e.ts_us, s) for s in t.spans for e in s.events if e.name == "guard.retry"),
                     key=lambda x: x[0])
    if not retries:
        return []
    first_ts, first_span = retries[0]
    run = max(t.by_name("agent.run"), key=lambda s: s.end_us, default=None)
    end = run.end_us if run else t.end_us
    extra_s = max(end - first_ts, 0) / 1e6
    return [ctx.cause(RULE_ID, first_span.span_id, f"답변 근거 확인이 답을 {len(retries)}번 되돌림 (+{fmt_dur(extra_s)})",
                      retries=len(retries), extra_s=round(extra_s, 2),
                      span_ids=list(dict.fromkeys(s.span_id for _, s in retries)))]
