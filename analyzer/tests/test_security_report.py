"""데이터 보안 화면 집계(/api/security/report). 요청 단위, 추적 기록을 읽어 사후 계산한다."""

from fastapi.testclient import TestClient

from main import create_app
from tests.factory import sp, tr, us
from tests.test_api import FakeStore
from tracer.security import RISK_LABEL, report, risk_rules

M = "[REDACTED]"
A, B, C, D, E, F, P = ("a" * 32, "b" * 32, "c" * 32, "d" * 32, "e" * 32, "f" * 32, "9" * 32)
FROM, TO = us(0), us(3600)


def root(id, t0, route="/api/chat", method="POST"):
    return sp(f"{method} {route}", t0, t0 + 5, id=id, service="demo-spring", kind="server",
              attrs={"http.route": route, "http.request.method": method})


def chat(id, parent, t0, provider, chars, **attrs):
    return sp("chat m", t0 + 1, t0 + 2, id=id, parent=parent, kind="client",
              attrs={"gen_ai.provider.name": provider, "app.request.chars": chars, **attrs})


def check(id, parent, t0, blocked=False, words=(), pii=None):
    attrs = {"app.precheck.blocked": blocked, "app.precheck.block_words": list(words),
             "app.precheck.block_word_count": len(words), "app.precheck.source": "message"}
    for k, v in (pii or {}).items():
        attrs[f"app.precheck.pii.{k}"] = v
    if pii:
        attrs["app.precheck.pii_total"] = sum(pii.values())
    return sp("content.precheck", t0 + 0.1, t0 + 0.2, id=id, parent=parent, attrs=attrs)


def traces():
    a = tr(root("ar", 10),
           check("ac", "ar", 10, pii={"MOBILE_PHONE": 1}),
           chat("al", "ar", 10, "openai", 1200, **{"app.redacted.count": 2,
                                                  "gen_ai.input.messages": f'[{{"content": "전화 {M}"}}]',
                                                  "gen_ai.output.messages": f'[{{"content": "메일 {M}"}}]'}),
           sp("execute_tool web_search", 13, 14, id="aw", parent="ar",
              attrs={"gen_ai.tool.name": "web_search", "app.tool.args_chars": 30, "app.redacted.count": 1,
                     "gen_ai.tool.call.arguments": f'{{"query": "{M} 주소"}}'}),
           trace_id=A)
    b = tr(root("br", 700, route="/api/chat-agent/stream"), chat("bl", "br", 700, "openai", 300), trace_id=B)
    c = tr(root("cr", 1300), chat("cl", "cr", 1300, "vllm", 50),
           sp("SELECT demo.demo_user", 1301, 1302, id="cd", parent="cr", service="demo-spring", kind="client",
              attrs={"db.system": "h2", "db.statement": f"select * where pw='{M}'", "app.redacted.count": 1}),
           trace_id=C)
    d = tr(root("dr", 2000), check("dc", "dr", 2000), chat("dl", "dr", 2000, "vllm", 80), trace_id=D)
    e = tr(root("er", 3000), check("ec", "er", 3000, blocked=True, words=["대외비"]), trace_id=E)
    f = tr(chat("fl", None, 3100, "openai", 999), trace_id=F)  # 들어온 요청이 없는 추적: 세지 않는다
    p = tr(root("pr", -100), chat("pl", "pr", -100, "openai", 10), trace_id=P)  # 직전 같은 길이 기간
    return [a, b, c, d, e, f, p]


def run():
    ts = traces()
    user = [t for t in ts if t.trace_id != F]  # api 가 들어온 요청만 넘긴다
    return report(user, FROM, TO, internal_providers={"vllm"}, content_enabled=False)


def test_requests_get_risk_and_reason():
    r = run()
    rows = {x.trace_id: x for x in r.requests}
    assert set(rows) == {A, B, C, D, E}  # 기간 밖(P)은 목록에 없다
    assert {k: v.risk for k, v in rows.items()} == {A: "high", B: "mid", C: "mid", D: "low", E: "low"}
    assert rows[A].reason == "회사 밖 호출 2건 + 기록에서 가린 민감한 값 3건 + 휴대전화 번호 1건"
    assert rows[B].reason == "회사 밖 호출 1건 · 민감한 값 없음"
    assert rows[C].reason == "회사 밖 호출 없음 · 기록에서 가린 민감한 값 1건"
    assert rows[D].reason == "회사 밖 호출 없음 · 민감한 값 없음"
    assert rows[A].route == "POST /api/chat" and rows[A].external_chars == 1230
    assert (rows[A].prechecked, rows[A].precheck_hit, rows[E].blocked, rows[B].prechecked) == (True, True, True, False)
    assert [x.trace_id for x in r.requests][:3] == [A, C, B]  # 높음 먼저, 같은 등급은 최근 것 먼저


def test_risk_rules_are_generated_from_config_conditions():
    rules = risk_rules([{"level": "high", "external": True, "sensitive": True},
                        {"level": "mid", "external": True}])
    assert [(x.level, x.text) for x in rules] == [
        ("high", "요청 내용 일부가 회사 밖(외부 AI 모델·웹 검색·웹 페이지 읽기)으로 나감, "
                 "그리고 개인정보나 비밀번호 같은 민감한 값이 들어 있었음"),
        ("mid", "요청 내용 일부가 회사 밖(외부 AI 모델·웹 검색·웹 페이지 읽기)으로 나감"),
        ("low", "위 조건에 맞지 않는 나머지 요청"),  # 빠진 조합은 낮음으로, 그 사실도 문장으로 보인다
    ]
    assert risk_rules([{"level": "low"}])[-1].text == "모든 요청"
    assert RISK_LABEL["mid"] == "중간"


def test_default_rules_from_config_cover_every_combination():
    r = run()
    assert [x.level for x in r.risk_rules] == ["high", "mid", "mid", "low"]
    assert all(x.text for x in r.risk_rules)


def test_funnel_and_unchecked_paths():
    r = run()
    assert {s.key: s.count for s in r.funnel} == {"all": 5, "hit": 2, "blocked": 1, "external": 2,
                                                  "external_sensitive": 1}
    u = r.unchecked
    assert (u.external_requests, u.prechecked, u.ratio) == (2, 1, 0.5)
    assert [(x.route, x.requests) for x in u.by_route] == [("POST /api/chat-agent/stream", 1)]


def test_io_split_by_attribute_that_held_the_erased_value():
    io = run().io
    assert (io.input, io.output, io.other, io.unknown, io.precheck) == (2, 1, 1, 0, 1)


def test_io_unknown_when_erased_place_is_not_recorded():
    t = tr(root("r", 10), chat("l", "r", 10, "openai", 5, **{"app.redacted.count": 3}), trace_id=A)
    io = report([t], FROM, TO, internal_providers=set(), content_enabled=False).io
    assert (io.input, io.output, io.other, io.unknown) == (0, 0, 0, 3)


def test_web_search_and_tools():
    r = run()
    w = r.web_search
    assert (w.calls, w.query_chars_total, w.query_chars_median, w.sensitive_calls, w.sensitive_query_calls) == \
        (1, 30, 30, 1, 1)
    tools = {(x.kind, x.target): x for x in r.tools}
    o = tools[("llm", "openai")]
    assert (o.calls, o.chars_sent, o.chars_median, o.chars_max, o.erased, o.sensitive_calls) == (2, 1500, 750, 1200, 2, 1)
    s = tools[("search", "web_search")]
    assert (s.calls, s.chars_sent, s.erased, s.sensitive_calls) == (1, 30, 1, 1)
    assert tools[("internal_llm", "vllm")].calls == 2
    assert [x.kind for x in r.tools][-1] == "internal_llm"  # 사내 모델은 맨 뒤


def test_top_requests_by_chars_sent_outside():
    assert run().top == [A, B]


def test_trend_buckets_and_previous_period():
    ts = traces()
    user = [t for t in ts if t.trace_id != F]
    r = report(user, FROM, TO, internal_providers={"vllm"}, content_enabled=False)
    tr_ = r.trend
    assert tr_.step_s == 300 and len(tr_.starts) == 12 and tr_.starts[0] == FROM
    by = {(s.group, s.key): s for s in tr_.series}
    ext = by[("external", "llm")]
    assert (ext.total, ext.prev_total) == (2, 1) and ext.values[0] == 1 and ext.values[2] == 1  # 10초·700초
    assert (by[("external", "search")].total, by[("blocked", "blocked")].total) == (1, 1)
    assert (by[("sensitive", "erased")].total, by[("sensitive", "MOBILE_PHONE")].label) == (4, "휴대전화 번호")
    assert (r.prev.requests, r.prev.external_calls, r.prev.high) == (1, 1, 0)


def test_trend_step_by_period_length():
    assert report([], 0, 24 * 3600 * 10**6, set(), False).trend.step_s == 3600
    assert report([], 0, 7 * 24 * 3600 * 10**6, set(), False).trend.step_s == 86400


def test_api_report_filters_requests_and_service():
    store = FakeStore(traces())
    with TestClient(create_app(store=store, web_dir=None)) as c:
        r = c.get("/api/security/report", params={"from": FROM, "to": TO}).json()
        assert {x["trace_id"] for x in r["requests"]} == {A, B, C, D, E}
        assert r["egress"]["external_calls"] == 3 and r["precheck"]["checks"] == 3
        assert r["prev"]["requests"] == 1
        assert not any(w in v for v in r["definitions"].values() for w in ("app.", "gen_ai", "Collector"))
        assert "demo-spring" in r["services"]
        assert {"from_us": FROM, "to_us": TO, "prev_from_us": FROM - (TO - FROM)}.items() <= r.items()
        prev_call = [x for x in store.calls if x["end_us"] == FROM]
        assert prev_call and prev_call[0]["start_us"] == FROM - (TO - FROM)
        c.get("/api/security/report", params={"from": FROM, "to": TO, "service": "demo-spring"})
        assert store.calls[-1]["service"] == "demo-spring"
    down = FakeStore([], up=False)
    with TestClient(create_app(store=down, web_dir=None)) as c:
        r = c.get("/api/security/report").json()
        assert r["requests"] == [] and r["funnel"][0]["count"] == 0
