from tests.factory import sp, tr
from tests.rules.conftest import only
from tracer.baseline import Baseline
from tracer.rules import run_rules


def test_fires_on_child_error_propagating_to_parents():
    t = tr(
        sp("POST /chat", 0, 5, id="root", kind="server", error=True, msg="500"),
        sp("execute_tool read_file", 1, 3, id="tool", parent="root", error=True, msg="FileNotFound"),
        sp("file.download", 1, 1.5, id="dl", parent="tool", kind="client", error=True, msg="404"),
    )
    [c] = only(run_rules(t, Baseline({}), []), "C4")
    assert c.span_id == "dl"
    assert c.message == "file.download 오류가 execute_tool read_file → POST /chat 까지 이어짐"
    assert c.evidence["chain"] == ["dl", "tool", "root"]


def test_does_not_fire_on_isolated_error():
    t = tr(sp("POST /chat", 0, 5, id="root", kind="server"),
           sp("file.download", 1, 1.5, parent="root", error=True, msg="404"))
    assert only(run_rules(t, Baseline({}), []), "C4") == []
