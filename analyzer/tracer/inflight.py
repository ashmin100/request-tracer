"""진행 중인 요청·구간.

AI 서버는 구간을 열 때 표시 span `span.started` 를 남긴다(app.inflight.span_id·name·kind·start_us).
같은 trace 에 그 id 의 진짜 span 이 도착했으면 표시는 버리고, 없으면 "진행 중" 구간으로 합성한다.
표시 span 자체는 어디에도 남기지 않는다.

루트(부모 없는 span, 또는 부모가 trace 밖에 있는 SERVER span. 예: 브라우저 span 이 저장되지 않은 요청)가
아직 없는 trace 는 마지막 구간이 끝난 지 grace 안이면 진행 중,
넘기면 끊긴 요청(incomplete)으로 본다.
"""

from __future__ import annotations

from tracer.model import Span, Trace
from tracer.spans import num, text

MARKER = "span.started"


def materialize(t: Trace, now_us: int, grace_us: int) -> Trace:
    real = [s for s in t.spans if s.name != MARKER]
    markers = [s for s in t.spans if s.name == MARKER]
    ids = {s.span_id for s in real}
    synth: list[Span] = []
    for m in markers:
        sid = text(m, "app.inflight.span_id")
        if not sid or sid in ids:
            continue
        ids.add(sid)
        start = int(num(m, "app.inflight.start_us") or m.start_us)
        parent = text(m, "app.inflight.parent_id") or (m.parent_id if m.parent_id != sid else None)
        synth.append(Span(
            span_id=sid, parent_id=parent, trace_id=t.trace_id, name=text(m, "app.inflight.name") or "(진행 중)",
            service=m.service, kind="internal", start_us=start, duration_us=max(now_us - start, 0),
            attrs={"app.inflight.kind": text(m, "app.inflight.kind")}, in_progress=True,
        ))
    in_progress = bool(synth)
    incomplete = False
    real_ids = {s.span_id for s in real}
    has_root = any(s.parent_id is None or (s.kind == "server" and s.parent_id not in real_ids) for s in real)
    if not in_progress and real and not has_root:
        last_end = max(s.end_us for s in real)
        in_progress = now_us - last_end <= grace_us
        incomplete = not in_progress
    return Trace(trace_id=t.trace_id, spans=real + synth, in_progress=in_progress, incomplete=incomplete)
