"""실제로 쓴 스킬: skill_resolver 가 도구 시작 이벤트에서 스킬 이름을 돌려주면 세 군데에 남긴다."""
from reqtrace import SpanBuilder
from tests.conftest import by_name
from tests.test_span_builder import ev, run


def resolver(tool, args):
    path = (args or {}).get("file_path", "")
    return path.split("/")[2] if tool == "read_file" and path.endswith("/SKILL.md") else None


META = {"lc_agent_name": "skill-executor"}


def _subagent_events():
    return [
        ev("on_tool_start", "task1", ["g"], "task"),
        ev("on_chain_start", "s1", ["g", "task1"], "skill-executor", metadata=META),
    ]


def test_skill_read_marks_tool_subagent_and_run(tracer, exporter):
    sb = SpanBuilder(tracer=tracer, skill_resolver=resolver)
    run(sb, _subagent_events())
    run(sb, [ev("on_tool_start", "r1", ["g", "task1", "s1", "tools"], "read_file",
                {"input": {"file_path": "/org-skills/pptx-generator/SKILL.md"}}, META),
             ev("on_tool_end", "r1", ["g", "task1", "s1", "tools"], "read_file", {"output": "x"}, META)])
    sb.close_all()
    spans = exporter.get_finished_spans()
    assert by_name(spans, "execute_tool read_file")[0].attributes["app.skill.name"] == "pptx-generator"
    assert by_name(spans, "subagent skill-executor")[0].attributes["app.skill.name"] == "pptx-generator"
    assert list(by_name(spans, "agent.run")[0].attributes["app.skills.used"]) == ["pptx-generator"]


def test_plain_file_read_has_no_skill(tracer, exporter):
    sb = SpanBuilder(tracer=tracer, skill_resolver=resolver)
    run(sb, [ev("on_tool_start", "r1", [], "read_file", {"input": {"file_path": "/session/a.txt"}})])
    sb.close_all()
    spans = exporter.get_finished_spans()
    assert "app.skill.name" not in by_name(spans, "execute_tool read_file")[0].attributes
    assert "app.skills.used" not in by_name(spans, "agent.run")[0].attributes


def test_same_skill_twice_listed_once_and_order_kept(tracer, exporter):
    sb = SpanBuilder(tracer=tracer, skill_resolver=resolver)
    for i, skill in enumerate(["a-skill", "b-skill", "a-skill"]):
        run(sb, [ev("on_tool_start", f"r{i}", [], "read_file", {"input": {"file_path": f"/org-skills/{skill}/SKILL.md"}})])
    sb.close_all()
    assert list(by_name(exporter.get_finished_spans(), "agent.run")[0].attributes["app.skills.used"]) == [
        "a-skill", "b-skill"]


def test_resolver_errors_are_ignored(tracer, exporter):
    def broken(tool, args):
        raise ValueError("x")

    sb = SpanBuilder(tracer=tracer, skill_resolver=broken)
    run(sb, [ev("on_tool_start", "r1", [], "read_file", {"input": {"file_path": "/x/SKILL.md"}})])
    sb.close_all()
    assert by_name(exporter.get_finished_spans(), "execute_tool read_file")
