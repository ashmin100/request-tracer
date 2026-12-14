"""C6 순서대로 기다린 호출: 같은 부모 아래 서로 다른 HTTP 호출(또는 DB 쿼리)을 하나씩 기다림.

동시에 보냈다면 줄일 수 있었던 시간(합계 - 가장 긴 것)으로 판정한다. 기준은 Sentry Consecutive HTTP
(3개 이상, 2000ms 이상)·Consecutive DB Queries(구간마다 30ms 이상, 100ms 이상) 기본값. 호출끼리 앞 결과를
쓰는지는 기록으로 알 수 없어 "확인해 볼 곳"으로만 알린다. 같은 호출을 반복한 줄은 C5 가 맡는다.
모델 API 호출은 뺀다. 에이전트는 앞 답을 보고 다음 호출을 정하므로 차례로 부르는 게 정상이다.
"""

from tracer.rules.base import Cause, RuleContext
from tracer.rules.c5 import repeat_key
from tracer.spans import fmt_dur, is_db, is_http_client, is_llm, is_model_api

RULE_ID = "C6"


def _runs(spans: list) -> list[list]:
    """시작 순으로 놓고, 앞 구간과 겹치면 줄을 끊는다."""
    runs: list[list] = []
    for s in sorted(spans, key=lambda x: x.start_us):
        if runs and s.start_us >= runs[-1][-1].end_us:
            runs[-1].append(s)
        else:
            runs.append([s])
    return runs


def check(ctx: RuleContext) -> list[Cause]:
    cfg = ctx.cfg
    groups: dict[tuple[str | None, str], list] = {}
    for s in ctx.trace.spans:
        if is_llm(s) or is_model_api(s):
            continue
        if is_http_client(s) and not is_db(s):
            groups.setdefault((s.parent_id, "http"), []).append(s)
        elif is_db(s) and s.duration_us / 1000 >= cfg["db_min_span_ms"]:
            groups.setdefault((s.parent_id, "db"), []).append(s)
    out = []
    for (_, kind), spans in groups.items():
        min_count, min_saved = (cfg["http_min_count"], cfg["http_min_saved_ms"]) if kind == "http" \
            else (cfg["db_min_count"], cfg["db_min_saved_ms"])
        for run in _runs(spans):
            if len(run) < min_count or len({repeat_key(s) for s in run}) == 1:
                continue
            ms = [s.duration_us / 1000 for s in run]
            saved = sum(ms) - max(ms)
            if saved < min_saved:
                continue
            out.append(ctx.cause(RULE_ID, run[0].span_id,
                                 f"순서대로 기다린 호출 {len(run)}개 {fmt_dur(sum(ms) / 1000)}: "
                                 f"동시에 보낼 수 있다면 최대 {fmt_dur(saved / 1000)} 단축",
                                 kind=kind, count=len(run), total_ms=round(sum(ms), 1), saved_ms=round(saved, 1),
                                 span_ids=[s.span_id for s in run]))
    return out
