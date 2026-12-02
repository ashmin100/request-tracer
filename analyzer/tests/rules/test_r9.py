from tests.factory import base_spans, llm, sp, tr
from tests.rules.conftest import only
from tracer.baseline import Baseline
from tracer.rules import run_rules


def reads(n, chars):
    return [
        sp("execute_tool read_file", 2 + i, 2.5 + i, parent="run", attrs={"app.tool.output_chars": chars})
        for i in range(n)
    ]


def test_fires_with_previous_tool_output_size():
    t = tr(*base_spans(20), llm(0.5, 2), *reads(10, 25_000), llm(13, 14, error=True, msg="maximum context length is 131072 tokens"))
    [c] = only(run_rules(t, Baseline({}), []), "R9")
    assert c.message == "직전 도구 결과 25만 자로 모델 한도 초과"
    assert c.evidence["tool_output_chars"] == 250_000


def test_fires_without_size():
    t = tr(*base_spans(20), llm(13, 14, error=True, msg="context length 140213 > 131072"))
    [c] = only(run_rules(t, Baseline({}), []), "R9")
    assert c.message == "모델 입력 한도 초과"


def test_does_not_fire_on_other_error():
    t = tr(*base_spans(20), *reads(10, 25_000), llm(13, 14, error=True, msg="rate limited"))
    assert only(run_rules(t, Baseline({}), []), "R9") == []
