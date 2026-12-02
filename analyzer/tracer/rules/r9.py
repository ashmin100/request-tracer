"""R9 모델 한도 초과: LLM 오류 메시지에 context length + 직전 도구 결과 크기 합."""

from tracer.rules.base import Cause, RuleContext
from tracer.spans import fmt_chars, is_llm, is_tool, layer, num

RULE_ID = "R9"


def check(ctx: RuleContext) -> list[Cause]:
    t = ctx.trace
    out = []
    for s in filter(is_llm, t.spans):
        msg = (s.error_message or "").lower()
        if not s.error or not any(w in msg for w in ctx.cfg["words"]):
            continue
        lay = layer(t, s)
        prev_end = max((p.end_us for p in t.spans if is_llm(p) and p.end_us <= s.start_us and layer(t, p) == lay),
                       default=t.start_us)
        sizes = [num(x, "app.tool.output_chars") for x in t.spans
                 if is_tool(x) and prev_end <= x.end_us <= s.start_us]
        known = [c for c in sizes if c is not None]
        chars = sum(known)
        text = f"직전 도구 결과 {fmt_chars(chars)}로 모델 한도 초과" if chars > 0 else "모델 입력 한도 초과"
        out.append(ctx.cause(RULE_ID, s.span_id, text, tool_output_chars=int(chars), tool_calls=len(sizes),
                             input_tokens=num(s, "gen_ai.usage.input_tokens")))
    return out
