"""R1 LLM 생성 속도 저하: 출력 토큰 ÷ 생성 시간이 같은 모델 평소의 70% 미만. 출력 50토큰 이상만 판정."""

from tracer.rules.base import Cause, RuleContext
from tracer.spans import gen_tps, is_llm, model_of, num

RULE_ID = "R1"


def check(ctx: RuleContext) -> list[Cause]:
    out = []
    for s in filter(is_llm, ctx.trace.spans):
        tokens = num(s, "gen_ai.usage.output_tokens")
        tps = gen_tps(s)
        if tps is None or tokens is None or tokens < ctx.cfg["min_output_tokens"]:
            continue
        model = model_of(s)
        key = f"tps:{model}"
        lk = ctx.lookup(key, s, "tps")
        base = lk.value
        if not base or tps >= base * ctx.cfg["ratio"]:
            continue
        msg = f"LLM 생성 속도 {tps:.0f} tok/s (평소 {base:.0f}의 {tps / base:.0%})"
        out.append(ctx.cause(RULE_ID, s.span_id, msg, tokens_per_sec=round(tps, 1), baseline_tps=round(base, 1),
                             output_tokens=tokens, model=model, **ctx.baseline.evidence(lk)))
    return out
