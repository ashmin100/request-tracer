from tests.factory import base_spans, llm, metric, tr
from tests.rules.conftest import only
from tracer.baseline import Baseline
from tracer.rules import run_rules

# 기본값: 입력 1k 토큰당 60ms, 최소 500ms → 2,000 토큰이면 예상 500ms, 3배 = 1.5초
B = Baseline({})


def test_fires_with_vllm_waiting_requests():
    t = tr(*base_spans(20), llm(1, 15, inp=2000, ft=8))
    [c] = only(run_rules(t, B, [metric(2, 6, 3), metric(5, 6, 1)]), "R3")
    assert c.message == "LLM 서버 대기열 3건 뒤에서 7.00초 대기"


def test_fires_with_queue_wait_attr_without_metrics():
    t = tr(*base_spans(20), llm(1, 15, inp=2000, ft=8, attrs={"app.llm.queue_wait_ms": 7000}))
    [c] = only(run_rules(t, B, []), "R3")
    assert c.message == "LLM 서버 대기열에서 7.00초 대기"


def test_trace_estimate_counts_only_other_waiters():
    t = tr(*base_spans(20), llm(1, 15, inp=2000, ft=8))
    # 추정치에서 waiting 1 은 이 요청 자신이다
    assert only(run_rules(t, B, [metric(2, 1, 1, "trace_estimate")]), "R3") == []


def test_does_not_fire_when_ttft_normal_even_with_queue():
    t = tr(*base_spans(20), llm(1, 15, inp=2000, ft=1.4))
    assert only(run_rules(t, B, [metric(1.2, 6, 3)]), "R3") == []


def test_does_not_fire_without_queue_signal():
    t = tr(*base_spans(20), llm(1, 15, inp=2000, ft=8))
    assert only(run_rules(t, B, [metric(2, 6, 0)]), "R3") == []
