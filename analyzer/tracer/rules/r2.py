"""R2 저장 대기: 도구 안 마지막 LLM 이 끝난 뒤 도구 끝까지 빈 시간 ≥ 2초, 그 사이 ES 쓰기."""

from tracer.rules.base import Cause, RuleContext
from tracer.spans import fmt_dur, is_llm, is_tool, tool_name

RULE_ID = "R2"


def check(ctx: RuleContext) -> list[Cause]:
    t = ctx.trace
    out = []
    for tool in filter(is_tool, t.spans):
        inner = [s for s in t.descendants(tool.span_id) if is_llm(s)]
        if not inner:
            continue
        last_end = max(s.end_us for s in inner)
        gap_s = (tool.end_us - last_end) / 1e6
        if gap_s < ctx.cfg["min_gap_s"]:
            continue
        writes = [s for s in t.spans if s.name == "es.write" and s.start_us < tool.end_us and s.end_us > last_end]
        if not writes:
            continue
        w = max(writes, key=lambda s: s.duration_us)
        out.append(ctx.cause(RULE_ID, w.span_id, f"도구 결과 반환 전 저장 대기 {fmt_dur(gap_s)}",
                             tool_span_id=tool.span_id, tool=tool_name(tool), gap_s=round(gap_s, 2),
                             es_write_s=round(w.duration_us / 1e6, 2), es_target=w.attrs.get("app.es.target")))
    return out
