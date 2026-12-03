"""R5 답 붙잡기: 마지막 메인 LLM 끝 → 사용자에게 첫 조각 사이 ≥ 1초.

첫 조각은 AI 서버 쪽 이벤트만 본다(agent.run·stream.hold·LLM span 과 같은 서비스). 예제 브라우저 화면(examples/demo-front)도
같은 이름 이벤트를 찍지만 그것은 네트워크를 거친 수신 시각이라 섞지 않는다. 앞 차례 LLM 이 안내 문장을
먼저 흘려보낼 수 있으므로, 마지막 메인 LLM 이 시작된 뒤의 첫 조각을 쓴다.
stream.hold 구간이 있으면 그 길이와 비교해 큰 값을 붙잡은 시간으로 본다.
"""

from tracer.rules.base import Cause, RuleContext
from tracer.spans import fmt_dur, is_llm, layer

RULE_ID = "R5"
EVENT = "stream.first_chunk_to_user"


def check(ctx: RuleContext) -> list[Cause]:
    t = ctx.trace
    hold = max(t.by_name("stream.hold"), key=lambda s: s.duration_us, default=None)
    ai_services = {s.service for s in t.spans if is_llm(s) or s.name in ("agent.run", "stream.hold")}
    mains = [s for s in t.spans if is_llm(s) and layer(t, s) == "main"]
    final = max(mains, key=lambda s: s.start_us, default=None)
    candidates = []
    if final is not None:
        candidates = [(e.ts_us, s) for s in t.spans if s.service in ai_services
                      for e in s.events if e.name == EVENT and e.ts_us >= final.start_us]
    first = min(candidates, key=lambda x: x[0], default=None)
    gap_s = (first[0] - final.end_us) / 1e6 if first and final else None
    hold_s = hold.duration_us / 1e6 if hold else None
    values = [v for v in (gap_s, hold_s) if v is not None]
    if not values or max(values) < ctx.cfg["min_gap_s"]:
        return []
    held = max(values)
    span_id = hold.span_id if hold else first[1].span_id
    return [ctx.cause(RULE_ID, span_id, f"답 검증으로 {fmt_dur(held)} 붙잡음", hold_s=round(held, 2),
                      first_chunk_gap_s=round(gap_s, 2) if gap_s is not None else None,
                      hold_span_s=round(hold_s, 2) if hold_s is not None else None)]
