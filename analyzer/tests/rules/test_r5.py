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


def test_ignores_browser_first_chunk_event():
    # 시연 브라우저도 첫 바이트를 받을 때 같은 이름 이벤트를 찍는다. 모든 LLM 보다 앞서므로 보지 않는다
    t = tr(
        sp("chat.submit", -0.5, 64, id="front", service="demo-front", kind="client",
           events=[ev("stream.first_chunk_to_user", 0.4)]),
        *base_spans(64),
        llm(1, 5, ft=1.5, attrs={"gen_ai.response.finish_reasons": ["tool_calls"]}),
        llm(42.0, 61.2, ft=43.1),
        sp("stream.hold", 61.2, 63.5, id="hold", parent="run"),
        sp("stream.send", 63.5, 63.6, parent="run", events=[ev("stream.first_chunk_to_user", 63.5)]),
    )
    [c] = only(run_rules(t, Baseline({}), []), "R5")
    assert c.span_id == "hold" and c.message == "답 검증으로 2.30초 붙잡음"


def test_preface_streamed_before_final_llm_is_not_the_first_chunk():
    # 앞 차례 LLM 이 안내 문장을 먼저 흘려보냈다(마지막 LLM 기준으로는 음수 간격). 마지막 LLM 시작 뒤의 첫 조각을 본다
    t = tr(
        *base_spans(64),
        llm(1, 5, ft=1.5, events=[]),
        sp("stream.send", 3, 3.1, parent="run", events=[ev("stream.first_chunk_to_user", 3)]),
        llm(42.0, 61.2, ft=43.1),
        sp("stream.send", 63.4, 63.5, parent="run", events=[ev("stream.first_chunk_to_user", 63.4)]),
    )
    [c] = only(run_rules(t, Baseline({}), []), "R5")
    assert c.message == "답 검증으로 2.20초 붙잡음"


def test_hold_span_wins_when_longer_than_event_gap():
    t = tr(
        *base_spans(64),
        llm(42.0, 61.2, ft=43.1),
        sp("stream.hold", 50, 53, id="hold", parent="run"),
        sp("stream.send", 43.2, 43.3, parent="run", events=[ev("stream.first_chunk_to_user", 43.2)]),
    )
    [c] = only(run_rules(t, Baseline({}), []), "R5")
    assert c.message == "답 검증으로 3.00초 붙잡음"
