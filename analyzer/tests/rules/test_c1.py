from tests.factory import sp, tr
from tests.rules.conftest import only
from tracer.baseline import Baseline
from tracer.rules import run_rules


def db(a, b):
    return sp("SELECT demo.users", a, b, id="db", parent="r", service="demo-spring", kind="client",
              attrs={"db.system": "h2", "db.operation": "SELECT"})


def root(total):
    return sp("POST /api/chat", 0, total, id="r", service="demo-spring", kind="server")


def test_fires_over_500ms():
    [c] = only(run_rules(tr(root(3), db(0.1, 1.3)), Baseline({}), []), "C1")
    assert c.message == "느린 DB 쿼리 1.20초 (h2)"


def test_fires_5x_baseline_under_500ms():
    b = Baseline({"duration:demo-spring:SELECT demo.users": [20.0] * 5})
    [c] = only(run_rules(tr(root(3), db(0.1, 0.25)), b, []), "C1")
    assert "평소" in c.message


def test_does_not_fire_fast_query():
    assert only(run_rules(tr(root(3), db(0.1, 0.12)), Baseline({}), []), "C1") == []


def test_es_spans_are_not_db_queries():
    t = tr(root(3), sp("es.write", 0, 2, parent="r", attrs={"db.system": "elasticsearch"}))
    assert only(run_rules(t, Baseline({}), []), "C1") == []


def test_relative_rule_ignores_queries_under_100ms():
    b = Baseline({"duration:demo-spring:SELECT demo.users": [0.2] * 5})
    assert only(run_rules(tr(root(3), db(0.1, 0.1039)), b, []), "C1") == []


def test_relative_rule_fires_at_150ms_vs_20ms():
    b = Baseline({"duration:demo-spring:SELECT demo.users": [20.0] * 5})
    [c] = only(run_rules(tr(root(3), db(0.1, 0.25)), b, []), "C1")
    assert c.message == "느린 DB 쿼리 150.0ms (h2, 평소 20.0ms)"
    assert c.evidence["ms"] == 150.0


def test_absolute_rule_fires_at_600ms_regardless_of_baseline():
    b = Baseline({"duration:demo-spring:SELECT demo.users": [590.0] * 5})
    [c] = only(run_rules(tr(root(3), db(0.1, 0.7)), b, []), "C1")
    assert c.message == "느린 DB 쿼리 600.0ms (h2, 평소 590.0ms)"
