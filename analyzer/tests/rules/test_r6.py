from tests.factory import base_spans, ev, llm, sp, tr
from tests.rules.conftest import only
from tracer.baseline import Baseline
from tracer.rules import run_rules


def test_fires_on_two_rejections():
    t = tr(
        *base_spans(80),
        llm(1, 4, attrs={"gen_ai.response.finish_reasons": ["tool_calls"]}),
        sp("execute_tool read_image", 4, 10, parent="run"),
        llm(10, 37, id="a1"),
        llm(37, 64, id="a2", events=[ev("guard.retry", 37, reason="number_not_in_tool_result", retry_no=1)]),
        llm(64, 78, id="a3", events=[ev("guard.retry", 64, reason="number_not_in_tool_result", retry_no=2)]),
    )
    [c] = only(run_rules(t, Baseline({}), []), "R6")
    assert c.message == "답변 근거 확인이 답을 2번 되돌림 (+54.0초)"
    assert c.span_id == "a2"


def test_retry_count_attr_also_counts():
    t = tr(*base_spans(80), llm(10, 37, id="a1"), llm(37, 64, id="a2", attrs={"app.guard.retry_count": 1}))
    [c] = only(run_rules(t, Baseline({}), []), "R6")
    assert "1번 되돌림" in c.message


def test_does_not_fire_without_retry_signal():
    t = tr(*base_spans(80), llm(10, 37), llm(37, 64))
    assert only(run_rules(t, Baseline({}), []), "R6") == []


def test_does_not_fire_when_llms_call_tools_between():
    t = tr(
        *base_spans(80),
        llm(10, 20, events=[ev("guard.retry", 10)]),
        sp("execute_tool x", 20, 25, parent="run"),
        llm(25, 30),
    )
    assert only(run_rules(t, Baseline({}), []), "R6") == []
