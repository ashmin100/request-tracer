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


def test_sub_second_times_are_shown_in_ms():
    b = Baseline({"duration:demo-spring:SELECT demo.users": [0.5] * 5})
    [c] = only(run_rules(tr(root(3), db(0.1, 0.1039)), b, []), "C1")
    assert c.message == "느린 DB 쿼리 3.9ms (h2, 평소 0.5ms)"
    assert c.evidence["ms"] == 3.9
