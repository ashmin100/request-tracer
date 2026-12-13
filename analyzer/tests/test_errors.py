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
    assert g.chain == ["chat qwen · context length <N> > <N>", "execute_tool read_file · tool failed", "POST /chat (받은 요청) · <N>"]
    assert sum(g.buckets) == 3 and len(g.buckets) == 12
    assert set(g.trace_ids) == {"a", "b", "c"}
    assert g.first_us < g.last_us
    assert "3건" in g.analysis and "R9" in g.analysis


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
    assert "결과 글로 넘겨" in g.analysis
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
    assert chain[1] == "POST /api/chat/text-stream (보낸 호출)"
    assert chain[2] == "POST /api/chat-agent/stream (받은 요청)"


def _fetch_fail(tid, t0, tool):
    return tr(
        sp("POST /chat", t0, t0 + 5, id=f"{tid}r", kind="server"),
        sp(f"execute_tool {tool}", t0 + 1, t0 + 3, id=f"{tid}t", parent=f"{tid}r"),
        sp("file.fetch_text", t0 + 1, t0 + 2, id=f"{tid}f", parent=f"{tid}t", kind="client", error=True, msg="HTTP 404"),
        trace_id=tid,
    )


def test_group_lists_each_path_with_count_most_common_first():
    # 같은 오류가 서로 다른 도구 안에서 났다. 마지막 건(summary)만 보여 주면 더 많은 쪽이 가려진다
    traces = [_fetch_fail("a", 0, "load_file_content"), _fetch_fail("b", 60, "load_file_content"),
              _fetch_fail("c", 120, "summary")]
    [g] = group_errors(traces, {})
    assert [(p.count, p.path[1]) for p in g.chains] == [(2, "execute_tool load_file_content"), (1, "execute_tool summary")]
    assert g.chain == g.chains[0].path  # 대표 경로는 가장 많은 경로
    assert "경로가 2가지" in g.analysis and "2건" in g.analysis


def test_single_path_group_keeps_one_chain():
    [g] = group_errors([_trace("a", 0), _trace("b", 60)], {})
    assert len(g.chains) == 1 and g.chains[0].count == 2 and g.chains[0].path == g.chain
    assert "가지" not in g.analysis


def test_paths_sharing_next_step_do_not_read_as_diverging_there():
    # 두 경로 모두 바로 위가 같은 도구이고 맨 위 입구만 다르다
    def t(tid, t0, entry):
        return tr(
            sp(entry, t0, t0 + 5, id=f"{tid}r", kind="server"),
            sp("execute_tool summary", t0 + 1, t0 + 3, id=f"{tid}t", parent=f"{tid}r"),
            sp("file.fetch_text", t0 + 1, t0 + 2, id=f"{tid}f", parent=f"{tid}t", kind="client", error=True, msg="HTTP 404"),
            trace_id=tid,
        )
    [g] = group_errors([t("a", 0, "POST /chat"), t("b", 60, "POST /chat"), t("c", 120, "POST /agent")], {})
    assert len(g.chains) == 2
    assert "오류가 execute_tool summary 쪽으로 이어졌다. 경로는 2가지다(가장 많은 경로 2건)." in g.analysis


def test_path_count_is_said_even_when_most_common_path_is_the_origin_alone():
    def root_err(tid, t0):
        return tr(sp("file.fetch_text", t0, t0 + 1, id=f"{tid}f", kind="client", error=True, msg="HTTP 404"), trace_id=tid)
    traces = [root_err("a", 0), root_err("b", 60), _fetch_fail("c", 120, "summary")]
    [g] = group_errors(traces, {})
    assert len(g.chains) == 2 and len(g.chain) == 1
    assert "경로가 2가지" in g.analysis
