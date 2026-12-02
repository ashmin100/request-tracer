from tests.factory import sp, tr
from tests.rules.conftest import only
from tracer.baseline import Baseline
from tracer.rules import run_rules


def ext(a, b, **kw):
    return sp("GET", a, b, id="x", parent="tool", kind="client",
              attrs={"http.request.method": "GET", "server.address": "api.search.example"}, **kw)


def base(total=5):
    return [sp("POST /chat", 0, total, id="root", kind="server"),
            sp("execute_tool web_search", 0.5, 4.5, id="tool", parent="root")]


def test_fires_when_untraced_call_takes_half_of_parent():
    [c] = only(run_rules(tr(*base(), ext(0.6, 3.9)), Baseline({}), []), "C2")
    assert c.message == "회사 밖 서버(api.search.example) 응답 대기 3.30초 (도구: 웹 검색 시간의 82%)"
    assert c.evidence["target"] == "회사 밖 서버(api.search.example)"


def test_internal_target_hides_address():
    t = tr(*base(), sp("POST", 0.6, 3.9, id="x", parent="tool", kind="client",
                      attrs={"http.url": "http://192.168.1.51:8000/v1/chat/completions"}))
    [c] = only(run_rules(t, Baseline({}), []), "C2")
    assert c.message == "사내 AI 모델 서버 응답 대기 3.30초 (도구: 웹 검색 시간의 82%)"
    assert "192.168" not in c.message + str(c.evidence) + c.explain


def test_does_not_fire_when_small_share():
    assert only(run_rules(tr(*base(), ext(0.6, 1.0)), Baseline({}), []), "C2") == []


def test_does_not_fire_when_callee_is_traced():
    callee = sp("POST /x", 0.7, 3.8, parent="x", service="other", kind="server")
    assert only(run_rules(tr(*base(), ext(0.6, 3.9), callee), Baseline({}), []), "C2") == []


def test_does_not_fire_under_llm_span():
    t = tr(sp("POST /chat", 0, 5, id="root", kind="server"),
           sp("chat qwen", 0.5, 4.5, id="tool", parent="root", kind="client"), ext(0.6, 4.4))
    assert only(run_rules(t, Baseline({}), []), "C2") == []
