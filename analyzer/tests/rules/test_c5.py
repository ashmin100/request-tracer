from tests.factory import base_spans, sp, tr
from tests.rules.conftest import only
from tracer.baseline import Baseline
from tracer.rules import run_rules


def root(total=3):
    return sp("POST /api/chat", 0, total, id="r", service="demo-spring", kind="server")


def q(i, a, b, stmt="select * from quota where user_id=?"):
    return sp("SELECT demo.token_quotas", a, b, id=f"q{i}", parent="r", service="demo-spring", kind="client",
              attrs={"db.system": "h2", "db.statement": stmt.replace("?", str(i))})


def run(t):
    return only(run_rules(t, Baseline({}), []), "C5")


def test_fires_on_six_sequential_same_queries_over_50ms():
    spans = [q(i, 0.1 + i * 0.02, 0.1 + i * 0.02 + 0.015) for i in range(6)]  # 15ms x 6 = 90ms
    [c] = run(tr(root(), *spans))
    assert c.span_id == "q0"
    assert c.message == "같은 호출 반복: SELECT demo.token_quotas 6번, 합계 90.0ms"
    assert c.evidence["count"] == 6


def test_five_is_not_enough():
    assert run(tr(root(), *[q(i, 0.1 + i * 0.02, 0.1 + i * 0.02 + 0.015) for i in range(5)])) == []


def test_total_under_50ms_does_not_fire():
    assert run(tr(root(), *[q(i, 0.1 + i * 0.01, 0.1 + i * 0.01 + 0.005) for i in range(8)])) == []


def test_overlapping_calls_are_not_sequential():
    assert run(tr(root(), *[q(i, 0.1, 0.13) for i in range(8)])) == []


def test_different_statements_are_not_repeats():
    spans = [q(i, 0.1 + i * 0.02, 0.1 + i * 0.02 + 0.015, stmt=f"select * from t{i} where id=?") for i in range(6)]
    assert run(tr(root(), *spans)) == []


def test_same_http_call_repeated():
    calls = [sp("GET", 1 + i * 0.1, 1 + i * 0.1 + 0.05, id=f"h{i}", parent="run", kind="client",
                attrs={"url.full": f"http://127.0.0.1:9000/files/{100 + i}"}) for i in range(6)]
    [c] = run(tr(*base_spans(3), *calls))
    assert "GET /files/{id}" in c.message


def test_llm_calls_are_not_repeats():
    calls = [sp("chat qwen", 1 + i, 1.5 + i, parent="run", kind="client") for i in range(6)]
    assert run(tr(*base_spans(9), *calls)) == []


def test_model_api_calls_in_agent_loop_are_not_repeats():
    # 에이전트는 앞 답을 보고 다음 모델 호출을 하므로 차례로 부르는 게 정상이다
    calls = [sp("POST", 1 + i, 1.5 + i, parent="run", kind="client",
                attrs={"url.full": "http://10.0.0.5:8000/v1/chat/completions"}) for i in range(8)]
    assert run(tr(*base_spans(10), *calls)) == []
