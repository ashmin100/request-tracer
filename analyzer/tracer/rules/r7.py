"""R7 첫 응답 없음: LLM span 이 첫 토큰 없이 타임아웃 오류. 입력에 이미지가 있으면 문구에 덧붙인다."""

from tracer.rules.base import Cause, RuleContext
from tracer.spans import fmt_dur, is_llm, num, ttft_ms

RULE_ID = "R7"
MB = 1024 * 1024


def check(ctx: RuleContext) -> list[Cause]:
    out = []
    for s in filter(is_llm, ctx.trace.spans):
        images = num(s, "app.input.images")
        if not s.error or ttft_ms(s) is not None:
            continue
        exc = s.event("exception")
        haystack = " ".join(str(x) for x in (s.error_message, exc and exc.attrs.get("exception.type")) if x).lower()
        if not any(w in haystack for w in ctx.cfg["timeout_words"]):
            continue
        max_bytes = num(s, "app.input.image_max_bytes")
        dur = s.duration_us / 1e6
        msg = f"모델 첫 응답 없음 {fmt_dur(dur)}"
        if images and images > 0:
            msg += f", 입력 이미지 {images:.0f}장" + (f"(최대 {max_bytes / MB:.0f}MB)" if max_bytes else "")
        else:
            images = max_bytes = None
        out.append(ctx.cause(RULE_ID, s.span_id, msg,
                             seconds=round(dur, 1), images=images, image_max_bytes=max_bytes))
    return out
