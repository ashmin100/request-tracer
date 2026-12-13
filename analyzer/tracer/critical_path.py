"""임계 경로: 요청이 끝나기까지 실제로 기다린 구간 사슬(Uber CRISP 의 critical path analysis).

부모 끝에서 시작해 그 전에 가장 늦게 끝난 자식을 고르고, 그 자식의 시작 시각으로 거슬러 올라가며
반복한다. 고른 자식 안에서도 같은 방법으로 내려간다. 다른 일과 겹쳐 돌아 기다림에 영향이 없던
구간은 빠진다. 나가는 호출(client)의 끝은 받는 서버(server) 구간이 끝난 시각까지 늘려 본다. 스트리밍
응답은 나가는 호출 구간이 응답 머리를 받으면 끝나지만 받는 서버는 그 뒤로도 일하기 때문이다. 같은
서버 안에서 응답 뒤에 도는 백그라운드 일은 늘리지 않는다.
"""

from __future__ import annotations

from tracer.model import Span, Trace

_SLACK_US = 1000  # 서버마다 시계가 조금씩 달라 생기는 1ms 안쪽 겹침은 앞뒤로 본다


def critical_path(trace: Trace) -> set[str]:
    ids = {s.span_id for s in trace.spans}
    kids: dict[str, list[Span]] = {}
    roots = []
    for s in trace.spans:
        if s.parent_id is None or s.parent_id not in ids:
            roots.append(s)
        else:
            kids.setdefault(s.parent_id, []).append(s)
    done: dict[str, int] = {}

    def finished(span: Span) -> int:
        if span.span_id not in done:
            done[span.span_id] = span.end_us  # 순환 기록이어도 멈추게 먼저 넣는다
            remote = [finished(c) for c in kids.get(span.span_id, []) if span.kind == "client" and c.kind == "server"]
            done[span.span_id] = max([span.end_us] + remote)
        return done[span.span_id]

    on: set[str] = set()
    stack = [(r, finished(r)) for r in roots]
    while stack:
        span, until = stack.pop()
        on.add(span.span_id)
        cursor = min(finished(span), until)
        left = list(kids.get(span.span_id, []))
        first = True
        while left:
            # 첫 자식은 지금 시각까지로 자른 끝으로 고른다. 그다음부터는 고른 자식이 시작하기 전에 끝난 것만 앞선 기다림이다
            ready = [c for c in left if c.start_us < cursor and (first or finished(c) <= cursor + _SLACK_US)]
            if not ready:
                break
            c = max(ready, key=lambda x: min(finished(x), cursor))
            stack.append((c, cursor))
            left.remove(c)
            cursor, first = c.start_us, False
    return on
