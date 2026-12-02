from hypothesis import given
from hypothesis import strategies as st

from tests.factory import ev, sp, tr
from tracer.errors import fingerprint, group_errors
from tracer.rules import Cause


def test_context_length_messages_share_fingerprint():
    a = fingerprint("context length 140213 > 131072")
    assert a == fingerprint("context length 150002 > 131072")
    assert a == "context length <N> > <N>"


def test_paths_urls_quotes_numbers():
    assert fingerprint("FileServer 404: /files/a/b.pptx") == "FileServer <N>: <path>"
    assert fingerprint("GET http://10.0.0.1:9200/usage/_doc failed") == "GET <path> failed"
    assert fingerprint("pandas KeyError: '매출액'") == "pandas KeyError: <val>"
    assert fingerprint('KeyError: "col"') == "KeyError: <val>"
    assert fingerprint("ES write timeout after 15.2s") == "ES write timeout after <N>s"


def test_emails_and_keys_removed():
    fp = fingerprint("auth failed for kim@example.com with key sk-abcdefghijklmnop1234 Bearer abcdefghijklmnopqrstu")
    assert "@" not in fp and "sk-" not in fp and "abcdefghijklmnopqrstu" not in fp
    assert fingerprint("메일 [REDACTED] 로 전송 실패") == "메일 로 전송 실패"


@given(st.text(max_size=200))
def test_fingerprint_is_idempotent_and_has_no_digits(msg):
    fp = fingerprint(msg)
    assert fingerprint(fp) == fp
    assert not any(ch.isdigit() for ch in fp.replace("<N>", ""))


@given(st.emails())
def test_fingerprint_never_keeps_email(email):
    assert email not in fingerprint(f"send to {email} failed")


def _trace(tid, t0, msg="context length 140213 > 131072"):
    return tr(
        sp("POST /chat", t0, t0 + 5, id=f"{tid}r", kind="server", error=True, msg="500"),
        sp("execute_tool read_file", t0 + 1, t0 + 3, id=f"{tid}t", parent=f"{tid}r", error=True, msg="tool failed"),
        sp("chat qwen", t0 + 1, t0 + 2, id=f"{tid}c", parent=f"{tid}t", error=True, msg=msg),
        trace_id=tid,
    )


def test_groups_origin_errors_with_chain_buckets_and_rule():
    traces = [_trace("a", 0), _trace("b", 60, "context length 150002 > 131072"), _trace("c", 120)]
    causes = {"a": [Cause(span_id="ac", rule_id="R9", severity="high", message="모델 입력 한도 초과", evidence={})]}
    [g] = group_errors(traces, causes)
    assert g.fingerprint == "context length <N> > <N>"
    assert g.count == 3 and g.service == "ai-server" and g.span_name == "chat qwen"
    assert g.swallowed is False and g.rule_id == "R9"
    assert g.chain == ["AI 모델 호출 · context length <N> > <N>", "도구: 파일 읽기 · tool failed", "POST /chat (받은 요청) · <N>"]
    assert sum(g.buckets) == 3 and len(g.buckets) == 12
    assert set(g.trace_ids) == {"a", "b", "c"}
    assert g.first_us < g.last_us
    assert "3건" in g.analysis and "R9" not in g.analysis and "규칙" not in g.analysis
    assert "찾은 원인: 모델 입력 한도 초과." in g.analysis


def test_swallowed_tool_errors_are_separate_groups():
    t = tr(
        sp("POST /chat", 0, 9, id="r", kind="server"),
        sp("execute_tool analyze_table", 1, 3, id="t1", parent="r",
           events=[ev("tool.error_swallowed", 2, **{"exception.type": "KeyError", "exception.message": "'매출'"})]),
        sp("execute_tool analyze_table", 4, 6, id="t2", parent="r",
           events=[ev("tool.error_swallowed", 5, **{"exception.type": "KeyError", "exception.message": "'비용'"})]),
    )
    [g] = group_errors([t], {})
    assert g.swallowed is True and g.count == 2
    assert g.fingerprint == "KeyError: <val>"
    assert "실패로 알리지 않고 오류 내용을 결과 글로 돌려줘" in g.analysis
    assert "예외" not in g.analysis and "에이전트" not in g.analysis
    assert group_errors([t], {}, swallowed=False) == []


def test_no_errors_no_groups():
    assert group_errors([tr(sp("POST /chat", 0, 1))], {}) == []


def test_group_has_handling_kind_and_tool():
    [g] = group_errors([_trace("a", 0)], {})
    assert g.handling == "failed" and g.span_kind == "llm" and g.tool_name == "read_file"


def test_swallowed_group_is_tool_kind_with_event_tool_name():
    t = tr(
        sp("POST /chat", 0, 9, id="r", kind="server"),
        sp("agent.run", 1, 8, id="a", parent="r",
           events=[ev("tool.error_swallowed", 2, **{"gen_ai.tool.name": "pandas_ai", "exception.type": "KeyError"})]),
    )
    [g] = group_errors([t], {})
    assert g.handling == "swallowed" and g.swallowed is True
    assert g.span_kind == "tool" and g.tool_name == "pandas_ai"


def test_span_kinds():
    def kind_of(name, kind="internal", attrs=None):
        t = tr(sp(name, 0, 1, id="x", kind=kind, attrs=attrs or {}, error=True, msg="boom"))
        return group_errors([t], {})[0].span_kind
    assert kind_of("execute_tool read_file") == "tool"
    assert kind_of("chat qwen") == "llm"
    assert kind_of("es.search") == "es"
    assert kind_of("parse pdf") == "parse"
    assert kind_of("SELECT", attrs={"db.system": "postgresql"}) == "db"
    assert kind_of("POST", kind="client", attrs={"url.full": "http://x/y"}) == "http"
    assert kind_of("POST /chat", kind="server") == "other"


def test_cancelled_requests_grouped_only_when_asked():
    old = tr(
        sp("POST /chat", 0, 5, id="r", kind="server", error=True, msg="GeneratorExit"),
        sp("chat qwen", 1, 3, id="l", parent="r", kind="client", error=True,
           events=[ev("exception", 3, **{"exception.type": "asyncio.CancelledError"})]),
        trace_id="o",
    )
    new = tr(sp("POST /chat", 0, 5, id="r2", kind="server", attrs={"app.request.cancelled": True},
                events=[ev("request.cancelled", 4)]), trace_id="n")
    assert group_errors([old, new], {}) == []
    gs = group_errors([old, new], {}, cancelled=True)
    assert {g.handling for g in gs} == {"cancelled"}
    by_name = {g.span_name: g for g in gs}
    assert by_name["chat qwen"].span_kind == "llm"
    assert by_name["POST /chat"].fingerprint == "request.cancelled" and by_name["POST /chat"].trace_ids == ["n"]
    assert all(g.swallowed is False for g in gs)


def test_chain_shows_path_for_bare_http_client_spans():
    # HTTP 클라이언트 구간은 이름이 메서드뿐이라 경로에 "POST" 만 남지 않게 주소 경로를 붙인다
    from tests.factory import sp, tr
    from tracer.errors import _chain_text

    t = tr(sp("POST /api/chat-agent/stream", 0, 5, id="w", service="demo-spring", kind="server"),
           sp("POST", 0.1, 4.9, id="c", parent="w", service="demo-spring", kind="client",
              attrs={"url.full": "http://127.0.0.1:8101/api/chat/text-stream"}),
           sp("agent.run", 0.2, 4.8, id="a", parent="c", error=True, msg="boom"))
    chain = _chain_text(t, t.spans[2], "RuntimeError")
    assert chain[1] == "AI 서버로 질문 넘기기"
    assert chain[2] == "웹 서버가 받은 채팅 질문"
