from tests.factory import base_spans, ev, sp, tr
from tests.rules.conftest import only
from tracer.baseline import Baseline
from tracer.rules import run_rules


def tool(name="save_file", **kw):
    return sp(f"execute_tool {name}", 2, 6, id="tool", parent="run",
              attrs={"gen_ai.tool.name": name, "app.tool.status": "success"}, **kw)


def test_fires_when_child_call_failed_but_tool_succeeded():
    t = tr(*base_spans(10), tool(),
           sp("file.upload", 3, 4, id="up", parent="tool", kind="client", error=True, msg="HTTP 404: not found",
              attrs={"http.response.status_code": 404}))
    [c] = only(run_rules(t, Baseline({}), []), "R11")
    assert c.severity == "high" and c.span_id == "tool"
    assert c.message == "도구가 오류를 결과로 넘김: 파일 만들기·저장 도구 안의 「파일 서버에 올리기」 실패(HTTP 404) 뒤 정상 결과로 답함"
    assert c.evidence["child_name"] == "file.upload" and c.evidence["status_code"] == 404
    assert c.evidence["child_span_id"] == "up" and c.evidence["event"] is None


def test_fires_on_5xx_without_error_status():
    t = tr(*base_spans(10), tool("load_file_content"),
           sp("GET", 3, 4, parent="tool", kind="client", attrs={"http.status_code": "502"}))
    [c] = only(run_rules(t, Baseline({}), []), "R11")
    assert "첨부 파일 내용 읽기 도구 안의 「GET」 실패(HTTP 502)" in c.message


def test_fires_on_swallowed_event():
    t = tr(*base_spans(10), tool("analyze_table", events=[ev("tool.error_swallowed", 5, **{"exception.type": "KeyError"})]))
    [c] = only(run_rules(t, Baseline({}), []), "R11")
    assert c.message == "도구가 오류를 결과로 넘김: analyze_table 도구 안의 오류(KeyError) 뒤 계속 진행"
    assert c.evidence["event"] == "tool.error_swallowed"


def test_does_not_fire_when_tool_itself_failed_or_children_ok():
    failed = tr(*base_spans(10), tool(error=True, msg="boom"),
                sp("file.upload", 3, 4, parent="tool", error=True, attrs={"http.response.status_code": 404}))
    assert only(run_rules(failed, Baseline({}), []), "R11") == []
    ok = tr(*base_spans(10), tool(), sp("file.upload", 3, 4, parent="tool", attrs={"http.response.status_code": 200}))
    assert only(run_rules(ok, Baseline({}), []), "R11") == []


def test_llm_error_inside_tool_is_not_r11():
    t = tr(*base_spans(10), tool(), sp("chat qwen", 3, 4, parent="tool", kind="client", error=True, msg="timeout"))
    assert only(run_rules(t, Baseline({}), []), "R11") == []
