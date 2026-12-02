"""R3 LLM 서버 대기열: 첫 토큰 시간 ≥ 입력 크기 기준 예상치의 3배 + 같은 시각 대기 요청 > 0."""

from tracer.rules.base import Cause, RuleContext
from tracer.spans import fmt_dur, is_llm, model_of, num, ttft_ms

RULE_ID = "R3"


def check(ctx: RuleContext) -> list[Cause]:
    out = []
    for s in filter(is_llm, ctx.trace.spans):
        ttft = ttft_ms(s)
        if ttft is None:
            continue
        inp = num(s, "gen_ai.usage.input_tokens") or 0
        key = f"ttft_per_ktok:{model_of(s)}"
        lk = ctx.lookup(key, s, "ttft_ms_per_ktok")
        per_ktok = lk.value
        expected = max(ctx.cfg["min_expected_ms"], (per_ktok or 0) * inp / 1000)
        if ttft < expected * ctx.cfg["ratio"]:
            continue
        end = s.start_us + int(ttft * 1000)
        # trace 기반 추정치의 waiting 에는 이 요청 자신이 들어 있다
        waiting = max(
            (m.waiting - (1 if m.source == "trace_estimate" else 0) for m in ctx.metrics if s.start_us <= m.ts_us <= end),
            default=0,
        )
        queue_ms = num(s, "app.llm.queue_wait_ms") or 0
        if waiting <= 0 and queue_ms <= 0:
            continue
        wait_s = (queue_ms or ttft) / 1000
        where = f"대기열 {waiting:.0f}건 뒤에서" if waiting > 0 else "대기열에서"
        out.append(ctx.cause(RULE_ID, s.span_id, f"LLM 서버 {where} {fmt_dur(wait_s)} 대기",
                             ttft_ms=round(ttft), expected_ms=round(expected), waiting=waiting,
                             queue_wait_ms=queue_ms or None, input_tokens=inp,
                             **ctx.baseline.evidence(lk)))
    return out
