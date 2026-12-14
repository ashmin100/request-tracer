from tests.factory import base_spans, sp, tr
from tests.rules.conftest import only
from tracer.baseline import Baseline
from tracer.rules import run_rules


def call(i, a, b, path=None):
    return sp("POST", a, b, id=f"h{i}", parent="run", kind="client",
              attrs={"url.full": f"http://127.0.0.1:9000/{path or f'svc{i}'}"})


def run(t):
    return only(run_rules(t, Baseline({}), []), "C6")


def test_fires_on_three_sequential_http_calls_saving_2s():
    t = tr(*base_spans(6), call(0, 0.2, 1.4), call(1, 1.5, 2.7), call(2, 2.8, 4.0))  # 1.2초 x 3, 줄일 수 있는 시간 2.4초
    [c] = run(t)
    assert c.span_id == "h0"
    assert c.message == "순서대로 기다린 호출 3개 3.60초: 동시에 보낼 수 있다면 최대 2.40초 단축"
    assert c.evidence["saved_ms"] == 2400.0


def test_two_calls_are_not_enough():
    assert run(tr(*base_spans(6), call(0, 0.2, 2.2), call(1, 2.3, 4.3))) == []


def test_saving_under_2s_does_not_fire():
    assert run(tr(*base_spans(6), call(0, 0.2, 0.8), call(1, 0.9, 1.5), call(2, 1.6, 2.2))) == []


def test_parallel_calls_do_not_fire():
    assert run(tr(*base_spans(6), call(0, 0.2, 2.2), call(1, 0.2, 2.2), call(2, 0.3, 2.3))) == []


def test_db_queries_each_30ms_saving_100ms():
    def db(i, a, b):
        return sp(f"SELECT demo.t{i}", a, b, id=f"d{i}", parent="r", service="demo-spring", kind="client",
                  attrs={"db.system": "h2"})
    t = tr(sp("POST /api/chat", 0, 1, id="r", service="demo-spring", kind="server"),
           db(0, 0.1, 0.16), db(1, 0.17, 0.23), db(2, 0.24, 0.30))  # 60ms x 3, 줄일 수 있는 시간 120ms
    [c] = run(t)
    assert c.evidence["kind"] == "db"


def test_db_queries_under_30ms_are_ignored():
    def db(i, a, b):
        return sp(f"SELECT demo.t{i}", a, b, parent="r", service="demo-spring", kind="client", attrs={"db.system": "h2"})
    t = tr(sp("POST /api/chat", 0, 1, id="r", service="demo-spring", kind="server"),
           *[db(i, 0.1 + i * 0.03, 0.1 + i * 0.03 + 0.025) for i in range(10)])
    assert run(t) == []


def test_same_call_repeated_is_left_to_c5():
    t = tr(*base_spans(9), *[call(i, 0.2 + i * 1.3, 1.4 + i * 1.3, path="same") for i in range(6)])
    assert run(t) == []


def test_model_api_calls_are_not_counted():
    # 에이전트는 앞 답을 보고 다음 모델 호출을 정하므로, 모델 API 를 차례로 부르는 것은 원인이 아니다
    t = tr(*base_spans(6), call(0, 0.2, 1.4, path="v1/chat/completions"), call(1, 1.5, 2.7),
           call(2, 2.8, 4.0, path="v1/chat/completions"), call(3, 4.1, 5.3))
    assert run(t) == []
