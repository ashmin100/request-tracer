from tests.factory import base_spans, ev, sp, tr
from tests.rules.conftest import only
from tracer.baseline import Baseline
from tracer.rules import run_rules


def tool(a, b, err=True, attrs=None, **kw):
    attrs = {"gen_ai.tool.name": "analyze_table", **(attrs or {})}
    return sp("execute_tool analyze_table", a, b, parent="run", attrs=attrs, error=err, **kw)


def test_fires_on_repeated_tool_failures_over_30pct():
    t = tr(*base_spans(192), tool(5, 55), tool(56, 106), tool(107, 159))
    [c] = only(run_rules(t, Baseline({}), []), "R8")
    assert c.message == "analyze_table 도구 3회 실패에 2분 32초"


def test_swallowed_errors_count_as_failures():
    sw = [ev("tool.error_swallowed", 50, **{"exception.type": "KeyError"})]
    t = tr(*base_spans(192), tool(5, 55, err=False, events=sw), tool(56, 106, err=False, attrs={"app.tool.status": "error"}))
    [c] = only(run_rules(t, Baseline({}), []), "R8")
    assert "2회 실패" in c.message


def test_does_not_fire_single_failure():
    assert only(run_rules(tr(*base_spans(192), tool(5, 155)), Baseline({}), []), "R8") == []


def test_does_not_fire_under_30pct():
    t = tr(*base_spans(192), tool(5, 6), tool(7, 8))
    assert only(run_rules(t, Baseline({}), []), "R8") == []


def other(a, b):
    return sp("execute_tool pandas_ai", a, b, parent="run", attrs={"gen_ai.tool.name": "pandas_ai"}, error=True)


def test_counts_failures_across_tools_in_one_request():
    # 모델이 표 분석 도구를 바꿔 가며 다시 시도한 경우: 도구별로는 30% 미만, 합치면 넘는다
    t = tr(*base_spans(100), other(5, 19), tool(20, 34), other(35, 49))
    [c] = only(run_rules(t, Baseline({}), []), "R8")
    assert c.message == "도구 3회 실패에 42.00초 (표 계산(스프레드시트) 2회 · analyze_table 1회)"
    assert c.evidence["failures"] == 3 and c.evidence["tools"] == {"pandas_ai": 2, "analyze_table": 1}
