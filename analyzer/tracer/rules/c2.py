"""C2 외부 호출 대기: 추적되지 않는 곳으로 나간 HTTP 호출이 부모 시간의 50% 이상.

호출받은 쪽 span 이 trace 안에 있으면(사내 서버) 시간은 그쪽 구간에서 설명되므로 뺀다.
LLM·ES·파일 내려받기 구간 아래의 HTTP 호출은 그 구간 규칙이 다룬다.
"""

from tracer.rules.base import Cause, RuleContext
from tracer.spans import fmt_dur, is_es, is_http_client, is_llm, text

RULE_ID = "C2"


def check(ctx: RuleContext) -> list[Cause]:
    t = ctx.trace
    out = []
    for s in filter(is_http_client, t.spans):
        parent = t.span(s.parent_id)
        if parent is None or parent.duration_us <= 0 or t.children(s.span_id):
            continue
        if is_llm(parent) or is_es(parent) or parent.name == "file.download" or is_llm(s) or is_es(s):
            continue
        ms = s.duration_us / 1000
        ratio = s.duration_us / parent.duration_us
        if ms < ctx.cfg["min_ms"] or ratio < ctx.cfg["ratio"]:
            continue
        host = text(s, "server.address") or text(s, "net.peer.name") or text(s, "url.full") or text(s, "http.url") or s.name
        out.append(ctx.cause(RULE_ID, s.span_id, f"외부 호출 대기 {fmt_dur(ms / 1000)} (부모 구간의 {ratio:.0%}, {host})",
                             ms=round(ms, 1), parent_span_id=parent.span_id, ratio=round(ratio, 3), target=host))
    return out
