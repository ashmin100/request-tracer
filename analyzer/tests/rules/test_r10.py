from tests.factory import base_spans, sp, tr
from tests.rules.conftest import only
from tracer.baseline import Baseline
from tracer.rules import run_rules


def prep(a, b):
    return sp("agent.prepare", a, b, id="prep", parent="run")


def test_fires_5x_baseline():
    b = Baseline({"duration:aichatter:agent.prepare": [800.0] * 5})
    [c] = only(run_rules(tr(*base_spans(40), prep(0.2, 27.8)), b, []), "R10")
    assert c.message == "에이전트 준비 27.60초 (평소 800.0ms)"


def test_does_not_fire_normal():
    b = Baseline({"duration:aichatter:agent.prepare": [800.0] * 5})
    assert only(run_rules(tr(*base_spans(40), prep(0.2, 1.2)), b, []), "R10") == []


def test_uses_default_when_few_samples():
    # 기본값 1초 → 5초 이상이면 걸림
    [c] = only(run_rules(tr(*base_spans(40), prep(0, 6)), Baseline({}), []), "R10")
    assert c.evidence["baseline_source"] == "default"
