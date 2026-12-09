"""서비스 지도 노드별 보안 숫자. 위험 등급은 데이터 보안 화면(report)과 같은 값이어야 한다."""

from tests.factory import sp, tr
from tracer.map_security import node_security
from tracer.security import report
from tracer.service_map import hops

INTERNAL = {"vllm"}


def root(id, t0=0.0, method="POST"):
    return sp(f"{method} /api/chat", t0, t0 + 5, id=id, service="demo-spring", kind="server",
              attrs={"http.route": "/api/chat", "http.request.method": method})


def ai(id, parent, t0=0.0):
    return sp("POST /chat", t0 + 0.5, t0 + 4.5, id=id, parent=parent, service="ai-server", kind="server")


def chat(id, parent, provider, t0=0.0, **attrs):
    return sp("chat m", t0 + 1, t0 + 2, id=id, parent=parent, kind="client",
              attrs={"gen_ai.provider.name": provider, **attrs})


def search(id, parent, t0=0.0):
    return sp("execute_tool web_search", t0 + 2, t0 + 3, id=id, parent=parent, attrs={"gen_ai.tool.name": "web_search"})


def traces():
    # high: 외부 모델 + 가린 값, mid: 외부 모델만, mid: 사내 모델 + 가린 값, low: 사내 모델만, low: 웹 서버만
    h = tr(root("hr"), ai("ha", "hr"), chat("hl", "ha", "openai", **{"app.redacted.count": 1}), trace_id="h" * 32)
    m1 = tr(root("mr"), ai("ma", "mr"), chat("ml", "ma", "openai"), search("mw", "ma"), trace_id="m" * 32)
    m2 = tr(root("nr"), ai("na", "nr"), chat("nl", "na", "vllm", **{"app.redacted.count": 2}), trace_id="n" * 32)
    lo = tr(root("lr"), ai("la", "lr"), chat("ll", "la", "vllm"), trace_id="l" * 32)
    only = tr(root("or"), sp("SELECT x", 1, 2, id="od", parent="or", service="demo-spring", kind="client",
                             attrs={"db.system": "h2"}), trace_id="o" * 32)
    return [h, m1, m2, lo, only]


def run(ts):
    return node_security(ts, {t.trace_id: hops(t, INTERNAL) for t in ts}, INTERNAL)


def test_high_mid_counts_per_node():
    r = run(traces())
    assert (r["demo-spring"].high, r["demo-spring"].mid, r["demo-spring"].requests) == (1, 2, 5)
    assert (r["ai-server"].high, r["ai-server"].mid, r["ai-server"].requests) == (1, 2, 4)
    assert (r["openai"].high, r["openai"].mid, r["openai"].requests) == (1, 1, 2)
    assert (r["vllm"].high, r["vllm"].mid, r["vllm"].requests) == (0, 1, 2)
    assert (r["web-search"].high, r["web-search"].mid, r["web-search"].requests) == (0, 1, 1)


def test_node_reached_only_by_low_risk_requests():
    db = run(traces())["database"]
    assert (db.high, db.mid, db.requests, db.external_calls) == (0, 0, 1, 0)


def test_external_llm_vs_internal_llm_calls():
    t = tr(root("r"), ai("a", "r"), chat("o1", "a", "openai"), chat("o2", "a", "openai", t0=2),
           chat("v1", "a", "vllm", t0=3), trace_id="a" * 32)
    r = run([t])
    assert r["openai"].external_calls == 2
    assert r["vllm"].external_calls == 0
    assert r["ai-server"].external_calls == 0 and r["demo-spring"].external_calls == 0


def test_web_search_hop_is_external():
    assert run(traces())["web-search"].external_calls == 1


def test_trace_without_user_request_is_not_counted():
    # 들어온 요청(server 구간)이 없는 추적과 CORS 사전 확인(OPTIONS)만 있는 추적은 보안 화면에서도 세지 않는다
    bare = tr(chat("fl", None, "openai", **{"app.redacted.count": 1}), trace_id="f" * 32)
    pre = tr(root("pr", method="OPTIONS"), trace_id="p" * 32)
    r = run([bare, pre])
    assert r == {}


def test_empty():
    assert node_security([], {}, INTERNAL) == {}


def test_agrees_with_security_report():
    ts = traces()
    rows = {x.trace_id: x for x in report(ts, ts[0].start_us, ts[0].start_us + 3600 * 10**6, INTERNAL, False).requests}
    r = run(ts)
    for name, sec in r.items():
        through = [rows[t.trace_id] for t in ts if any(h.target == name for h in hops(t, INTERNAL))]
        assert (sec.high, sec.mid, sec.requests) == (
            sum(x.risk == "high" for x in through), sum(x.risk == "mid" for x in through), len(through)), name
    # 이 표본에는 같은 노드 안에 겹친 LLM 구간이 없어 회사 밖 호출 합계도 보안 화면과 같다
    assert sum(s.external_calls for s in r.values()) == sum(x.external_calls for x in rows.values())


def test_external_calls_match_security_report_with_nested_llm_spans():
    # 외부 모델 구간 안에 또 외부 모델 구간이 있으면 보안 화면처럼 둘 다 센다
    t = tr(root("r"), ai("a", "r"), chat("l1", "a", "openai"), chat("l2", "l1", "openai"), trace_id="x" * 32)
    rep = report([t], t.start_us, t.start_us + 3600 * 10**6, INTERNAL, False)
    assert run([t])["openai"].external_calls == rep.requests[0].external_calls == 2
