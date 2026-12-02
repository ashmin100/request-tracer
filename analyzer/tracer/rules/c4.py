"""C4 오류 연쇄: 자식 오류가 부모 오류로 이어진 경로. 맨 아래(처음 난) 오류 span 에 붙인다."""

from tracer.model import Span, Trace
from tracer.rules.base import Cause, RuleContext
from tracer.spans import is_cancelled, step_label

RULE_ID = "C4"


def error_chain(t: Trace, s: Span) -> list[Span]:
    """s 에서 시작해 오류인 부모가 이어지는 동안 위로 올라간 경로."""
    chain, seen = [s], {s.span_id}
    cur = t.span(s.parent_id)
    while cur is not None and cur.error and cur.span_id not in seen:
        chain.append(cur)
        seen.add(cur.span_id)
        cur = t.span(cur.parent_id)
    return chain


def check(ctx: RuleContext) -> list[Cause]:
    t = ctx.trace
    if is_cancelled(t):  # 사용자가 중단한 요청의 오류는 연쇄로 보지 않는다
        return []
    out = []
    for s in t.spans:
        if not s.error or any(c.error for c in t.children(s.span_id)):
            continue  # 오류가 처음 난 곳(오류 자식이 없는 오류 span)만
        chain = error_chain(t, s)
        if len(chain) < ctx.cfg["min_chain"]:
            continue
        path = " → ".join(step_label(c) for c in chain[1:])
        out.append(ctx.cause(RULE_ID, s.span_id, f"{step_label(s)} 오류가 {path} 까지 이어짐",
                             chain=[c.span_id for c in chain], names=[c.name for c in chain],
                             origin_message=s.error_message))
    return out
