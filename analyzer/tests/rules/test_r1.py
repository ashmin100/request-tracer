from tests.factory import base_spans, llm, tr
from tracer.baseline import Baseline
from tracer.rules import run_rules

BASE = Baseline({"tps:qwen": [83.0] * 5})


def ids(causes, rule):
    return [c for c in causes if c.rule_id == rule]


def test_fires_when_generation_below_70pct():
    # 출력 1,412 토큰 ÷ (61.2 - 43.1)s = 78 → 낮추려고 887 토큰
    t = tr(*base_spans(62), llm(42.0, 61.2, out=887, ft=43.1))
    [c] = ids(run_rules(t, BASE, []), "R1")
    assert c.message == "LLM 생성 속도 49 tok/s (평소 83의 59%)"
    assert c.evidence["baseline_source"] == "data"


def test_does_not_fire_at_normal_speed():
    t = tr(*base_spans(62), llm(42.0, 61.2, out=1500, ft=43.1))
    assert ids(run_rules(t, BASE, []), "R1") == []


def test_skips_without_output_tokens_or_first_token():
    t = tr(*base_spans(62), llm(42.0, 61.2, out=None, ft=43.1), llm(1, 5, out=10, ft=None))
    assert ids(run_rules(t, BASE, []), "R1") == []


def test_skips_under_50_output_tokens():
    t = tr(*base_spans(62), llm(42.0, 61.2, out=49, ft=43.1))  # 2.7 tok/s 지만 출력이 짧다
    assert ids(run_rules(t, BASE, []), "R1") == []


def test_skips_tokens_per_sec_attr_without_output_tokens():
    t = tr(*base_spans(62), llm(1, 20, out=None, ft=None, attrs={"app.llm.tokens_per_sec": 30}))
    assert ids(run_rules(t, BASE, []), "R1") == []


def test_uses_tokens_per_sec_attr_when_no_first_token():
    t = tr(*base_spans(62), llm(1, 20, out=900, ft=None, attrs={"app.llm.tokens_per_sec": 30}))
    [c] = ids(run_rules(t, BASE, []), "R1")
    assert c.message.startswith("LLM 생성 속도 30 tok/s")
