from tests.factory import base_spans, sp, tr
from tests.rules.conftest import only
from tracer.baseline import Baseline
from tracer.rules import run_rules


def prep(a, b):
    return sp("agent.prepare", a, b, id="prep", parent="run")


def test_fires_5x_baseline():
    b = Baseline({"duration:ai-server:agent.prepare": [800.0] * 5})
    [c] = only(run_rules(tr(*base_spans(40), prep(0.2, 27.8)), b, []), "R10")
    assert c.message == "에이전트 준비 27.60초 (평소 800.0ms)"


def test_does_not_fire_normal():
    b = Baseline({"duration:ai-server:agent.prepare": [800.0] * 5})
    assert only(run_rules(tr(*base_spans(40), prep(0.2, 1.2)), b, []), "R10") == []


def test_uses_default_when_few_samples():
    # 기본값 1초 → 5초 이상이면 걸림
    [c] = only(run_rules(tr(*base_spans(40), prep(0, 6)), Baseline({}), []), "R10")
    assert c.evidence["baseline_source"] == "default"


def test_default_applies_to_any_service_name():
    # 서비스 이름과 무관하게 기본값(1초)으로 판정한다
    t = tr(*base_spans(40), sp("agent.prepare", 0, 6, id="prep", parent="run", service="my-agent"))
    [c] = only(run_rules(t, Baseline({}), []), "R10")
    assert c.evidence["baseline_source"] == "default" and c.evidence["baseline_ms"] == 1000
    assert "duration:ai-server:agent.prepare" not in Baseline({}).config["defaults"]
    assert "agent_prepare_ms" in Baseline({}).config["defaults"]
