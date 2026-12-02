from tests.factory import base_spans, llm, sp, tr
from tests.rules.conftest import only
from tracer.baseline import Baseline
from tracer.rules import run_rules


def tool_with_write(write_start, write_end, tool_end):
    return tr(
        *base_spans(tool_end + 5),
        sp("execute_tool read_file", 6.0, tool_end, id="tool", parent="run", attrs={"gen_ai.tool.name": "read_file"}),
        llm(19.5, 26.8, parent="tool", layer="in_tool", ft=20.4),
        sp("es.write", write_start, write_end, id="esw", parent="tool", kind="client", attrs={"app.es.target": "usage"}),
    )


def test_fires_when_tool_waits_for_es_write_after_last_llm():
    causes = run_rules(tool_with_write(26.8, 42.0, 42.0), Baseline({}), [])
    [c] = only(causes, "R2")
    assert c.span_id == "esw"
    assert c.message == "도구 결과 반환 전 저장 대기 15.20초"
    assert c.evidence["tool_span_id"] == "tool"


def test_does_not_fire_when_gap_short():
    assert only(run_rules(tool_with_write(26.8, 27.0, 27.5), Baseline({}), []), "R2") == []


def test_does_not_fire_without_es_write_in_gap():
    t = tr(
        *base_spans(50),
        sp("execute_tool read_file", 6.0, 42.0, id="tool", parent="run"),
        llm(19.5, 26.8, parent="tool", layer="in_tool"),
    )
    assert only(run_rules(t, Baseline({}), []), "R2") == []


def test_skips_tool_without_inner_llm():
    t = tr(*base_spans(50), sp("execute_tool x", 6, 42, id="tool", parent="run"), sp("es.write", 7, 41, parent="tool"))
    assert only(run_rules(t, Baseline({}), []), "R2") == []
