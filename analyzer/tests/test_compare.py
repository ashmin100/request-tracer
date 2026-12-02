from tests.factory import base_spans, llm, sp, tr
from tracer.compare import SEGMENTS, compare


def test_segments_keyed_by_span_kind():
    t = tr(
        *base_spans(64),
        sp("agent.prepare", 0.2, 1.0, parent="run"),
        sp("execute_tool read_file", 6, 42, id="tool", parent="run"),
        sp("parse pptx", 6.4, 19.5, parent="tool"),
        llm(19.5, 26.8, parent="tool", layer="in_tool"),
        sp("es.write", 26.8, 42.0, parent="tool"),
        llm(1, 6), llm(42, 61.2),
        sp("stream.hold", 61.2, 63.5, parent="run"),
    )
    [row] = compare([t])
    assert list(row.segments) == SEGMENTS == ["준비", "파싱", "도구 안 LLM", "ES 저장", "메인 LLM", "답 붙잡기"]
    assert row.segments["준비"] == 800.0
    assert row.segments["파싱"] == 13100.0
    assert row.segments["도구 안 LLM"] == 7300.0
    assert row.segments["ES 저장"] == 15200.0
    assert row.segments["메인 LLM"] == 24200.0
    assert row.segments["답 붙잡기"] == 2300.0
    assert row.total_ms == 64000.0 and row.trace_id == "t1"


def test_rows_in_start_order_and_missing_segments_zero():
    a = tr(*base_spans(5), trace_id="a")
    b = tr(*base_spans(5), trace_id="b")
    b.spans[:] = [s.model_copy(update={"start_us": s.start_us - 10}) for s in b.spans]
    rows = compare([a, b])
    assert [r.trace_id for r in rows] == ["b", "a"]
    assert all(v == 0.0 for v in rows[0].segments.values())
