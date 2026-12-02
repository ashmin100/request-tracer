from tests.factory import base_spans, ev, llm, sp, tr
from tests.rules.conftest import only
from tracer.baseline import Baseline
from tracer.rules import run_rules

RETRY = "number_not_in_tool_result"


def test_fires_on_two_rejections_and_measures_until_agent_run_end():
    t = tr(
        *base_spans(80),  # agent.run 은 0.1-80초
        llm(1, 4, attrs={"gen_ai.response.finish_reasons": ["tool_calls"]}),
        sp("execute_tool read_image", 4, 10, parent="run"),
        llm(10, 37, id="a1"),
        llm(37, 64, id="a2", events=[ev("guard.retry", 37, reason=RETRY, retry_no=1)]),
        llm(64, 78, id="a3", events=[ev("guard.retry", 64, reason=RETRY, retry_no=2)]),
    )
    [c] = only(run_rules(t, Baseline({}), []), "R6")
    assert c.message == "답변 근거 확인이 답을 2번 되돌림 (+43.00초)"
    assert c.span_id == "a2"
    assert c.evidence["retries"] == 2


def test_fires_on_single_retry_without_llm_streak():
    # 도구 호출 사이에 낀 되돌림 1번이어도 건다(연속 LLM 조건 없음)
    t = tr(*base_spans(30), llm(10, 20, id="a", events=[ev("guard.retry", 18, reason=RETRY)]),
           sp("execute_tool x", 20, 25, parent="run"), llm(25, 29))
    [c] = only(run_rules(t, Baseline({}), []), "R6")
    assert c.message == "답변 근거 확인이 답을 1번 되돌림 (+12.00초)"


def test_does_not_fire_without_retry_event():
    t = tr(*base_spans(80), llm(10, 37), llm(37, 64, attrs={"app.guard.retry_count": 1}))
    assert only(run_rules(t, Baseline({}), []), "R6") == []
