from opentelemetry.trace import SpanKind, StatusCode

from reqtrace import precheck_span, record_precheck
from tests.conftest import by_name

PII_VALUE = "900101-1234567"
DOC_TEXT = f"원문 본문 {PII_VALUE} 비밀단어"


def _attrs_and_events(span):
    values = [str(v) for v in span.attributes.values()]
    values += [str(v) for e in span.events for v in e.attributes.values()]
    return values


def test_records_detection_counts_and_words(tracer, exporter, monkeypatch):
    monkeypatch.setattr("reqtrace.spans.get_tracer", lambda: tracer)
    with precheck_span("write", text_chars=len(DOC_TEXT)) as s:
        record_precheck(s, {"비밀단어": 2, "기밀": 1}, {"RRN": 1, "EMAIL": 0}, blocked=False)
    span = by_name(exporter.get_finished_spans(), "content.precheck")[0]
    a = span.attributes
    assert span.kind == SpanKind.INTERNAL
    assert a["app.precheck.source"] == "write"
    assert a["app.precheck.text_chars"] == len(DOC_TEXT)
    assert a["app.precheck.blocked"] is False
    assert a["app.precheck.block_word_count"] == 2
    assert list(a["app.precheck.block_words"]) == ["비밀단어", "기밀"]
    assert a["app.precheck.pii_total"] == 1
    assert a["app.precheck.pii.RRN"] == 1
    assert a["app.precheck.pii.EMAIL"] == 0


def test_block_words_are_capped(tracer, exporter, monkeypatch):
    monkeypatch.setattr("reqtrace.spans.get_tracer", lambda: tracer)
    words = {f"{i:02d}" + "가" * 80: 1 for i in range(30)}
    with precheck_span("url") as s:
        record_precheck(s, words, {}, blocked=True)
    a = by_name(exporter.get_finished_spans(), "content.precheck")[0].attributes
    assert len(a["app.precheck.block_words"]) == 20
    assert all(len(w) <= 50 for w in a["app.precheck.block_words"])
    assert a["app.precheck.block_word_count"] == 30
    assert a["app.precheck.blocked"] is True


def test_blocked_is_not_an_error(tracer, exporter, monkeypatch):
    monkeypatch.setattr("reqtrace.spans.get_tracer", lambda: tracer)
    with precheck_span("file_document") as s:
        record_precheck(s, {"x": 1}, {}, blocked=True)
    span = by_name(exporter.get_finished_spans(), "content.precheck")[0]
    assert span.status.status_code != StatusCode.ERROR


def test_never_stores_pii_values_or_text(tracer, exporter, monkeypatch):
    monkeypatch.setattr("reqtrace.spans.get_tracer", lambda: tracer)
    with precheck_span("write", text_chars=len(DOC_TEXT)) as s:
        record_precheck(s, {"비밀단어": 1}, {"RRN": 1}, blocked=True)
    for v in _attrs_and_events(by_name(exporter.get_finished_spans(), "content.precheck")[0]):
        assert PII_VALUE not in v and DOC_TEXT not in v


def test_pii_type_keys_are_sanitized(tracer, exporter, monkeypatch):
    monkeypatch.setattr("reqtrace.spans.get_tracer", lambda: tracer)
    with precheck_span("write") as s:
        record_precheck(s, [], {"사번 번호": 2}, blocked=False)
    a = by_name(exporter.get_finished_spans(), "content.precheck")[0].attributes
    assert a["app.precheck.pii.사번_번호"] == 2


def test_noop_when_tracing_off(monkeypatch):
    # 추적이 꺼지면 tracer 가 기록하지 않는 span 을 준다. 기록 함수도 조용히 넘어간다.
    from opentelemetry.trace import NoOpTracer
    monkeypatch.setattr("reqtrace.spans.get_tracer", lambda: NoOpTracer())
    with precheck_span("write", text_chars=3) as s:
        assert not s.is_recording()
        record_precheck(s, {"x": 1}, {"RRN": 1}, blocked=True)
