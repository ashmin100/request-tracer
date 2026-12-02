"""입력·출력 기록(TRACE_CONTENT_ENABLED=true 일 때만)."""
import json

import pytest
from langchain_core.messages import AIMessage, AIMessageChunk, HumanMessage, SystemMessage, ToolMessage

from reqtrace import NoopBuilder, SpanBuilder
from tests.conftest import by_name
from tests.test_span_builder import ev, run

B64 = "data:image/png;base64," + "iVBORw0KGgo" * 500
CONTENT_KEYS = {"gen_ai.input.messages", "gen_ai.output.messages", "gen_ai.tool.call.arguments",
                "gen_ai.tool.call.result", "app.request.query", "app.response.text", "app.prompt.preview"}


def _events():
    msgs = [SystemMessage("시스템 규칙"),
            HumanMessage(content=[{"type": "text", "text": "이 그림 설명"},
                                  {"type": "image_url", "image_url": {"url": B64}}])]
    out = AIMessage("확인할게요", tool_calls=[{"name": "summary", "args": {"file_id": "f1"}, "id": "c1"}],
                    response_metadata={"finish_reason": "tool_calls"})
    return [
        ev("on_chat_model_start", "m1", [], "qwen", {"input": {"messages": [msgs]}}, {"ls_model_name": "qwen"}),
        ev("on_chat_model_stream", "m1", [], "qwen", {"chunk": AIMessageChunk(content="확인")}, {"ls_model_name": "qwen"}),
        ev("on_chat_model_end", "m1", [], "qwen", {"output": out}, {"ls_model_name": "qwen"}),
        ev("on_tool_start", "t1", [], "summary", {"input": {"file_id": "f1", "query": "요약"}}),
        ev("on_tool_end", "t1", [], "summary", {"output": ToolMessage("요약 결과", tool_call_id="c1")}),
    ]


def _all_values(spans):
    return [str(v) for s in spans for v in s.attributes.values()] + \
        [str(v) for s in spans for e in s.events for v in e.attributes.values()]


def test_content_recorded_when_enabled(tracer, exporter, monkeypatch):
    monkeypatch.setenv("TRACE_CONTENT_ENABLED", "true")
    sb = SpanBuilder(tracer=tracer)
    run(sb, _events())
    sb.set_content("app.request.query", "질문 원문")
    sb.set_content("app.response.text", "최종 답")
    sb.close_all()
    spans = exporter.get_finished_spans()
    llm = by_name(spans, "chat qwen")[0].attributes
    inp = json.loads(llm["gen_ai.input.messages"])
    assert [m["role"] for m in inp] == ["system", "user"]
    assert inp[0]["parts"] == [{"type": "text", "content": "시스템 규칙"}]
    assert inp[1]["parts"] == [{"type": "text", "content": "이 그림 설명"}, {"type": "text", "content": "[image]"}]
    out = json.loads(llm["gen_ai.output.messages"])
    assert out[0]["role"] == "assistant" and out[0]["finish_reason"] == "tool_calls"
    assert out[0]["parts"] == [{"type": "text", "content": "확인할게요"},
                               {"type": "tool_call", "id": "c1", "name": "summary", "arguments": {"file_id": "f1"}}]
    tool = by_name(spans, "execute_tool summary")[0].attributes
    assert json.loads(tool["gen_ai.tool.call.arguments"]) == {"file_id": "f1", "query": "요약"}
    assert tool["gen_ai.tool.call.result"] == "요약 결과"
    root = by_name(spans, "agent.run")[0].attributes
    assert root["app.request.query"] == "질문 원문"
    assert root["app.response.text"] == "최종 답"
    assert not any("iVBORw0KGgo" in v for v in _all_values(spans))


def test_nothing_recorded_when_disabled(tracer, exporter, monkeypatch):
    monkeypatch.delenv("TRACE_CONTENT_ENABLED", raising=False)
    sb = SpanBuilder(tracer=tracer)
    run(sb, _events())
    sb.set_content("app.request.query", "질문 원문")
    sb.close_all()
    for s in exporter.get_finished_spans():
        assert not CONTENT_KEYS & set(s.attributes), s.name
    assert not any("질문 원문" in v or "시스템 규칙" in v for v in _all_values(exporter.get_finished_spans()))


def test_long_content_is_clipped_with_note_and_json_stays_valid(tracer, exporter, monkeypatch):
    monkeypatch.setenv("TRACE_CONTENT_ENABLED", "true")
    monkeypatch.setenv("TRACE_CONTENT_MAX_CHARS", "100")
    sb = SpanBuilder(tracer=tracer)
    msgs = [SystemMessage("가" * 80), HumanMessage("나" * 300)]
    run(sb, [ev("on_chat_model_start", "m1", [], "qwen", {"input": {"messages": [msgs]}}, {"ls_model_name": "qwen"}),
             ev("on_tool_start", "t1", [], "write_file", {"input": {"content": "다" * 1000}})])
    sb.set_content("app.request.query", "라" * 150)
    sb.close_all()
    spans = exporter.get_finished_spans()
    inp = json.loads(by_name(spans, "chat qwen")[0].attributes["gen_ai.input.messages"])
    assert inp[0]["parts"][0]["content"] == "가" * 80
    assert inp[1]["parts"][0]["content"] == "나" * 20 + "…(280자 생략)"
    args = json.loads(by_name(spans, "execute_tool write_file")[0].attributes["gen_ai.tool.call.arguments"])
    assert args["content"] == "다" * 100 + "…(900자 생략)"
    assert by_name(spans, "agent.run")[0].attributes["app.request.query"] == "라" * 100 + "…(50자 생략)"


def test_serialization_clips_before_dumping(tracer, monkeypatch):
    """큰 값을 통째로 직렬화한 뒤 자르지 않는다: json.dumps 에 넘어가는 글자가 상한 근처여야 한다."""
    import reqtrace._text as text_mod
    monkeypatch.setenv("TRACE_CONTENT_ENABLED", "true")
    monkeypatch.setenv("TRACE_CONTENT_MAX_CHARS", "100")
    seen = []
    real = text_mod.json.dumps
    monkeypatch.setattr(text_mod.json, "dumps", lambda obj, **kw: seen.append(real(obj, **kw)) or seen[-1])
    sb = SpanBuilder(tracer=tracer)
    run(sb, [ev("on_tool_start", "t1", [], "write_file", {"input": {"content": "다" * 1_000_000}})])
    sb.close_all()
    assert seen and max(len(s) for s in seen) < 300


def test_noop_builder_accepts_set_content():
    NoopBuilder().set_content("app.request.query", "x")


# ── 검색·재정렬 구간의 찾은 문서 목록(app.retrieval.documents) ─────────────────────

def _docs(n):
    return [{"t": f"문서{i}", "s": i / 10, "id": i, "x": f"본문{i}"} for i in range(n)]


def _fields(d):
    return d["t"], d.get("s"), d.get("id"), d.get("x")


def _search_span(tracer, exporter, monkeypatch, result, fields=_fields):
    from reqtrace import retrieval_documents, traced
    monkeypatch.setattr("reqtrace.spans.get_tracer", lambda: tracer)

    @traced("es.search", result_attributes=lambda r: retrieval_documents(r, fields))
    def search():
        return result

    assert search() is result
    return by_name(exporter.get_finished_spans(), "es.search")[0].attributes


def test_retrieval_documents_top10_in_order_when_enabled(tracer, exporter, monkeypatch):
    monkeypatch.setenv("TRACE_CONTENT_ENABLED", "true")
    attrs = _search_span(tracer, exporter, monkeypatch, _docs(12))
    docs = json.loads(attrs["app.retrieval.documents"])
    assert len(docs) == 10
    assert docs[0] == {"title": "문서0", "score": 0.0, "id": "0", "preview": "본문0"}
    assert docs[9] == {"title": "문서9", "score": 0.9, "id": "9", "preview": "본문9"}


def test_retrieval_documents_not_recorded_when_disabled(tracer, exporter, monkeypatch):
    monkeypatch.delenv("TRACE_CONTENT_ENABLED", raising=False)
    attrs = _search_span(tracer, exporter, monkeypatch, _docs(3))
    assert "app.retrieval.documents" not in attrs


def test_retrieval_documents_missing_fields_are_null(tracer, exporter, monkeypatch):
    monkeypatch.setenv("TRACE_CONTENT_ENABLED", "true")
    attrs = _search_span(tracer, exporter, monkeypatch, [{"t": None}], fields=lambda d: (d["t"], None, None, None))
    assert json.loads(attrs["app.retrieval.documents"]) == [{"title": None, "score": None, "id": None, "preview": None}]


def test_retrieval_documents_titles_go_through_content_rules(tracer, exporter, monkeypatch):
    """제목도 원문 기록과 같은 규칙: base64 이미지는 [image], 길이 상한을 넘으면 자른다."""
    monkeypatch.setenv("TRACE_CONTENT_ENABLED", "true")
    monkeypatch.setenv("TRACE_CONTENT_MAX_CHARS", "30")
    result = [{"t": B64}, {"t": "가" * 100}]
    attrs = _search_span(tracer, exporter, monkeypatch, result)
    docs = json.loads(attrs["app.retrieval.documents"])
    assert docs[0]["title"] == "[image]"
    assert docs[1]["title"].startswith("가") and docs[1]["title"].endswith("자 생략)")
    assert "iVBORw0KGgo" not in attrs["app.retrieval.documents"]


def test_retrieval_documents_skips_bad_items_and_never_raises(tracer, exporter, monkeypatch):
    monkeypatch.setenv("TRACE_CONTENT_ENABLED", "true")
    attrs = _search_span(tracer, exporter, monkeypatch, [{"t": "좋음", "s": 1}, "문자열", {"t": "점수 이상", "s": "x"}])
    assert json.loads(attrs["app.retrieval.documents"]) == [{"title": "좋음", "score": 1.0, "id": None, "preview": None}]

    def boom(_):
        raise RuntimeError("꺼내기 실패")
    exporter.clear()
    assert "app.retrieval.documents" not in _search_span(tracer, exporter, monkeypatch, 42, fields=boom)


def test_retrieval_documents_preview_is_first_80_chars_whitespace_collapsed(tracer, exporter, monkeypatch):
    monkeypatch.setenv("TRACE_CONTENT_ENABLED", "true")
    text = "첫 줄\n\n  둘째   줄\t" + "가" * 200
    attrs = _search_span(tracer, exporter, monkeypatch, [{"t": "제목", "x": text}, {"t": "그림", "x": B64}])
    docs = json.loads(attrs["app.retrieval.documents"])
    assert docs[0]["preview"] == ("첫 줄 둘째 줄 " + "가" * 200)[:80]
    assert docs[1]["preview"] == "[image]"
