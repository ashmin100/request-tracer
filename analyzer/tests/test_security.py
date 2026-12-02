from tests.factory import sp, tr
from tracer.security import summarize


def llm(provider, chars=None, key="gen_ai.provider.name", **kw):
    attrs = {key: provider} if provider else {}
    if chars is not None:
        attrs["app.request.chars"] = chars
    return sp("chat m", 1, 2, parent="r", kind="client", attrs=attrs, **kw)


def root():
    return sp("POST /chat", 0, 3, id="r", kind="server")


def test_counts_external_internal_and_search():
    traces = [
        tr(root(), llm("vllm", 500), trace_id="a"),
        tr(root(), llm("openai", 1200), llm("openai", 300), trace_id="b"),
        tr(root(), llm("anthropic", key="gen_ai.system"), trace_id="c"),
        tr(root(), llm("local"), sp("execute_tool web_search", 1, 2, parent="r", attrs={"app.tool.args_chars": 40}), trace_id="d"),
    ]
    s = summarize(traces, internal_providers={"vllm", "local"}, content_enabled=False)
    assert s.external_calls == 4  # openai 2 + anthropic 1 + 검색 1
    assert s.internal_only_ratio == 0.25  # a 만 사내 모델만
    by = {e.target: e for e in s.egress}
    assert by["openai"].kind == "llm" and by["openai"].calls == 2 and by["openai"].chars_sent == 1500
    assert by["anthropic"].chars_sent == 0
    assert by["web_search"].kind == "search" and by["web_search"].chars_sent == 40
    assert by["vllm"].kind == "internal_llm" and by["local"].calls == 1
    assert s.content_enabled is False


def test_missing_provider_counted_as_external_unknown():
    s = summarize([tr(root(), llm(None))], internal_providers={"vllm"}, content_enabled=False)
    assert s.external_calls == 1
    assert s.egress[0].target == "(제공자 미기록)"


def test_redacted_counts_and_content_flag():
    t = tr(sp("POST /chat", 0, 3, id="r", attrs={"app.redacted.count": 4}),
           sp("x", 1, 2, parent="r", attrs={"app.redacted.count": 2, "app.prompt.preview": "hi"}))
    s = summarize([t, tr(root(), trace_id="z")], internal_providers=set(), content_enabled=False)
    assert s.redacted == {"total": 6, "spans": 2, "requests": 1}
    assert s.content_enabled is True  # 원문 미리보기가 실제로 저장돼 있으면 켜진 것으로 본다


def test_content_flag_from_stored_input_output():
    t = tr(root(), sp("chat m", 1, 2, parent="r", attrs={"gen_ai.provider.name": "vllm", "gen_ai.input.messages": "[]"}))
    assert summarize([t], internal_providers={"vllm"}, content_enabled=False).content_enabled is True


def test_url_read_tool_is_external():
    t = tr(root(), sp("execute_tool fetch_url", 1, 2, parent="r", attrs={"app.tool.args_chars": 25}))
    s = summarize([t], internal_providers=set(), content_enabled=False)
    assert s.external_calls == 1 and (s.egress[0].kind, s.egress[0].chars_sent) == ("url", 25)


def test_empty():
    s = summarize([], internal_providers={"vllm"}, content_enabled=False)
    assert s.external_calls == 0 and s.internal_only_ratio == 0.0 and s.egress == []
