"""C3 평소보다 느림: 같은 이름 span 의 최근 중앙값 대비 3배 이상. 임계 경로 위 구간만 본다.

표본이 min_samples 미만이면 걸지 않는다(설정 기본값과 비교하지 않음). 다른 일과 겹쳐 돌아
요청이 기다리지 않은 구간은 줄여도 전체 시간이 그대로라 원인으로 보지 않는다(tracer/critical_path.py).
"""

from tracer.critical_path import critical_path
from tracer.rules.base import Cause, RuleContext
from tracer.spans import display_name, duration_key, fmt_dur, is_asgi_internal, is_llm, is_model_api

RULE_ID = "C3"


def check(ctx: RuleContext) -> list[Cause]:
    out = []
    on_path = critical_path(ctx.trace)
    for s in ctx.trace.spans:
        if s.span_id not in on_path or is_asgi_internal(s) or is_llm(s) or is_model_api(s):  # LLM 시간은 출력 길이에 따라 원래 크게 다르다(R1·R3 이 맡음)
            continue
        ms = s.duration_us / 1000
        key = duration_key(s)
        lk = ctx.lookup(key, s)
        base, source = lk.value, lk.source
        if source != "data" or not base or ms < ctx.cfg["min_ms"] or ms < base * ctx.cfg["ratio"]:
            continue
        out.append(ctx.cause(RULE_ID, s.span_id,
                             f"평소보다 느림: {display_name(s)} {fmt_dur(ms / 1000)} (평소 {fmt_dur(base / 1000)}의 {ms / base:.1f}배)",
                             ms=round(ms, 1), baseline_ms=round(base, 1), times=round(ms / base, 2),
                             **ctx.baseline.evidence(lk)))
    return out
