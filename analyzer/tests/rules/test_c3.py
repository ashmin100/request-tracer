from tests.factory import base_spans, sp, tr
from tests.rules.conftest import only
from tracer.baseline import Baseline
from tracer.rules import run_rules

B = Baseline({"duration:aichatter:es.search": [300.0] * 5})


def test_fires_3x_same_name_median():
    t = tr(*base_spans(5), sp("es.search", 1, 2.2, id="q", parent="run"))
    [c] = only(run_rules(t, B, []), "C3")
    assert c.message == "평소보다 느림: es.search 1.20초 (평소 0.30초의 4.0배)"


def test_does_not_fire_without_data_baseline():
    t = tr(*base_spans(5), sp("es.search", 1, 2.2, parent="run"))
    assert only(run_rules(t, Baseline({}), []), "C3") == []


def test_does_not_fire_normal():
    t = tr(*base_spans(5), sp("es.search", 1, 1.4, parent="run"))
    assert only(run_rules(t, B, []), "C3") == []


def test_not_duplicated_when_specific_rule_fired():
    b = Baseline({"duration:aichatter:agent.prepare": [800.0] * 5})
    t = tr(*base_spans(40), sp("agent.prepare", 0.2, 27.8, id="prep", parent="run"))
    causes = run_rules(t, b, [])
    assert [c.rule_id for c in causes if c.span_id == "prep"] == ["R10"]


def test_does_not_fire_on_asgi_internal_spans():
    b = Baseline({"duration:aichatter:POST /chat http receive": [3.0] * 5,
                  "duration:aichatter:POST /chat http send": [3.0] * 5})
    t = tr(*base_spans(12), sp("POST /chat http receive", 0, 9.5, parent="root"),
           sp("POST /chat http send", 0, 9.5, parent="root"))
    assert only(run_rules(t, b, []), "C3") == []


def test_does_not_fire_with_four_samples():
    t = tr(*base_spans(5), sp("es.search", 1, 2.2, parent="run"))
    assert only(run_rules(t, Baseline({"duration:aichatter:es.search": [300.0] * 4}), []), "C3") == []
