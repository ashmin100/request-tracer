from tests.factory import base_spans, sp, tr
from tests.rules.conftest import only
from tracer.baseline import Baseline
from tracer.rules import run_rules

B = Baseline({"duration:ai-server:es.search": [300.0] * 5})


def test_fires_3x_same_name_median():
    t = tr(*base_spans(5), sp("es.search", 1, 2.2, id="q", parent="run"))
    [c] = only(run_rules(t, B, []), "C3")
    assert c.message == "평소보다 느림: es.search 1.20초 (평소 300.0ms의 4.0배)"


def test_does_not_fire_without_data_baseline():
    t = tr(*base_spans(5), sp("es.search", 1, 2.2, parent="run"))
    assert only(run_rules(t, Baseline({}), []), "C3") == []


def test_does_not_fire_normal():
    t = tr(*base_spans(5), sp("es.search", 1, 1.4, parent="run"))
    assert only(run_rules(t, B, []), "C3") == []


def test_not_duplicated_when_specific_rule_fired():
    b = Baseline({"duration:ai-server:agent.prepare": [800.0] * 5})
    t = tr(*base_spans(40), sp("agent.prepare", 0.2, 27.8, id="prep", parent="run"))
    causes = run_rules(t, b, [])
    assert [c.rule_id for c in causes if c.span_id == "prep"] == ["R10"]


def test_does_not_fire_on_asgi_internal_spans():
    b = Baseline({"duration:ai-server:POST /chat http receive": [3.0] * 5,
                  "duration:ai-server:POST /chat http send": [3.0] * 5})
    t = tr(*base_spans(12), sp("POST /chat http receive", 0, 9.5, parent="root"),
           sp("POST /chat http send", 0, 9.5, parent="root"))
    assert only(run_rules(t, b, []), "C3") == []


def test_does_not_fire_with_four_samples():
    t = tr(*base_spans(5), sp("es.search", 1, 2.2, parent="run"))
    assert only(run_rules(t, Baseline({"duration:ai-server:es.search": [300.0] * 4}), []), "C3") == []


def test_fast_calls_to_other_target_do_not_set_usual():
    # 18101 로 간 빠른 호출(2ms)은 8101 로 간 호출의 평소 값이 아니다
    fast = [tr(*base_spans(5), sp("POST", 0.1, 0.102, parent="run", kind="client",
                                  attrs={"url.full": "http://127.0.0.1:18101/x"}), trace_id=f"f{i}") for i in range(5)]
    t = tr(*base_spans(5), sp("POST", 0.1, 0.37, parent="run", kind="client",
                              attrs={"server.address": "127.0.0.1", "server.port": 8101}))
    assert only(run_rules(t, Baseline.from_traces(fast), []), "C3") == []
    same = [tr(*base_spans(5), sp("POST", 0.1, 0.102, parent="run", kind="client",
                                  attrs={"server.address": "127.0.0.1", "server.port": 8101}), trace_id=f"s{i}") for i in range(5)]
    assert only(run_rules(t, Baseline.from_traces(same), []), "C3")


def test_llm_spans_are_not_c3():
    b = Baseline({"duration:ai-server:chat qwen": [1300.0] * 5})
    t = tr(*base_spans(20), sp("chat qwen", 1, 17.3, parent="run", kind="client"))
    assert only(run_rules(t, b, []), "C3") == []


def test_does_not_fire_off_critical_path():
    # es.search 가 느려도 같은 시간에 더 늦게 끝난 모델 호출을 기다렸다면, es.search 를 줄여도 전체는 그대로다
    t = tr(*base_spans(5), sp("es.search", 1, 2.2, parent="run"), sp("chat qwen", 1, 4.9, parent="run", kind="client"))
    assert only(run_rules(t, B, []), "C3") == []


def test_fires_on_critical_path_after_parallel_work():
    t = tr(*base_spans(5), sp("chat qwen", 0.2, 0.9, parent="run", kind="client"), sp("es.search", 1, 2.2, id="q", parent="run"))
    [c] = only(run_rules(t, B, []), "C3")
    assert c.span_id == "q"


def test_model_api_http_calls_are_not_c3():
    # 모델 호출의 HTTP 구간도 모델 호출과 같다. 생성 속도·대기열 규칙이 맡는다
    b = Baseline({"duration:ai-server:POST /v1/chat/completions@10.0.0.5:8000": [350.0] * 5})
    t = tr(*base_spans(10), sp("POST", 1, 5.2, parent="run", kind="client",
                               attrs={"url.full": "http://10.0.0.5:8000/v1/chat/completions"}))
    assert only(run_rules(t, b, []), "C3") == []
