from tests.factory import base_spans, ev, llm, sp, tr
from tests.rules.conftest import only
from tracer.baseline import Baseline
from tracer.rules import run_rules


def test_fires_from_hold_span_and_first_chunk_event():
    t = tr(
        *base_spans(64),
        llm(42.0, 61.2, ft=43.1),
        sp("stream.hold", 61.2, 63.5, id="hold", parent="run"),
        sp("stream.send", 63.5, 63.6, parent="run", events=[ev("stream.first_chunk_to_user", 63.5)]),
    )
    [c] = only(run_rules(t, Baseline({}), []), "R5")
    assert c.span_id == "hold"
    assert c.message == "답 검증으로 2.30초 붙잡음"


def test_fires_from_event_only():
    t = tr(*base_spans(64), llm(42.0, 61.2, ft=43.1, id="final"))
    t.spans[1].events.append(ev("stream.first_chunk_to_user", 63.0))
    [c] = only(run_rules(t, Baseline({}), []), "R5")
    assert c.message == "답 검증으로 1.80초 붙잡음"


def test_does_not_fire_when_streamed_during_generation():
    t = tr(*base_spans(64), llm(1, 5, ft=1.5), llm(42.0, 61.2, ft=43.1))
    t.spans[1].events.append(ev("stream.first_chunk_to_user", 43.2))
    assert only(run_rules(t, Baseline({}), []), "R5") == []


def test_skips_without_event_or_hold():
    assert only(run_rules(tr(*base_spans(64), llm(42.0, 61.2)), Baseline({}), []), "R5") == []
