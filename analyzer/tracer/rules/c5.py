"""C5 같은 호출 반복(N+1): 같은 부모 아래 같은 DB 쿼리·HTTP 호출이 겹치지 않고 연달아 여러 번.

기준은 Sentry N+1 Queries 탐지기 기본값(5개 초과, 합계 50ms 초과). HTTP 도 같은 기준으로 본다.
모델 API 호출은 뺀다. 에이전트는 앞 답을 보고 다음 호출을 정하므로 차례로 부르는 게 정상이다.
"""

import re

from tracer.rules.base import Cause, RuleContext
from tracer.spans import call_target, display_name, fmt_dur, is_db, is_http_client, is_llm, is_model_api, text

RULE_ID = "C5"
_LITERAL = re.compile(r"'(?:[^']|'')*'|\b\d+(?:\.\d+)?\b")


def repeat_key(s) -> str | None:
    """같은 호출로 볼 열쇠. 쿼리는 숫자·문자열 값을 지운 문장, HTTP 는 대상과 경로(숫자 조각은 {id})."""
    if is_llm(s) or is_model_api(s):
        return None
    if is_db(s):
        stmt = text(s, "db.query.text") or text(s, "db.statement")
        return f"db|{s.name}|{_LITERAL.sub('?', stmt) if stmt else ''}"
    if is_http_client(s):
        return f"http|{display_name(s)}|{call_target(s) or ''}"
    return None


def sequential(spans: list) -> list:
    """시작 순으로 놓고, 앞 구간이 끝난 뒤 시작한 것만 이어 붙인 가장 긴 줄."""
    run: list = []
    for s in sorted(spans, key=lambda x: x.start_us):
        if not run or s.start_us >= run[-1].end_us:
            run.append(s)
    return run


def check(ctx: RuleContext) -> list[Cause]:
    groups: dict[tuple[str | None, str], list] = {}
    for s in ctx.trace.spans:
        key = repeat_key(s)
        if key:
            groups.setdefault((s.parent_id, key), []).append(s)
    out = []
    for spans in groups.values():
        run = sequential(spans)
        total_ms = sum(s.duration_us for s in run) / 1000
        if len(run) <= ctx.cfg["count_over"] or total_ms <= ctx.cfg["total_ms_over"]:
            continue
        first = run[0]
        out.append(ctx.cause(RULE_ID, first.span_id,
                             f"같은 호출 반복: {display_name(first)} {len(run)}번, 합계 {fmt_dur(total_ms / 1000)}",
                             count=len(run), total_ms=round(total_ms, 1), span_ids=[s.span_id for s in run]))
    return out
