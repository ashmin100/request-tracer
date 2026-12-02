"""요청에서 실제로 쓴 스킬: 요청 한 건 화면에만 보인다."""

from fastapi.testclient import TestClient

from main import create_app
from tests.factory import sp, tr
from tests.test_api import FakeStore

A = "5" * 32
B = "6" * 32


def with_run_attr():
    return tr(
        sp("POST /chat", 0, 9, id="r", kind="server"),
        sp("agent.run", 0.1, 9, id="run", parent="r", attrs={"app.skills.used": ["xlsx", "pdf"]}),
        sp("execute_tool read_skill", 1, 2, parent="run", attrs={"app.skill.name": "xlsx"}),
        trace_id=A,
    )


def without_run_attr():
    return tr(
        sp("POST /chat", 0, 9, id="r", kind="server"),
        sp("agent.run", 0.1, 9, id="run", parent="r"),
        sp("execute_tool a", 1, 2, parent="run", attrs={"app.skill.name": "pptx"}),
        sp("subagent b", 2, 3, parent="run", attrs={"app.skill.name": "docx"}),
        sp("execute_tool c", 3, 4, parent="run", attrs={"app.skill.name": "pptx"}),
        trace_id=B,
    )


def test_detail_skills_used_and_span_skill():
    with TestClient(create_app(store=FakeStore([with_run_attr(), without_run_attr()]), web_dir=None)) as c:
        d = c.get(f"/api/traces/{A}").json()
        assert d["skills_used"] == ["xlsx", "pdf"]
        by = {s["name"]: s["skill"] for s in d["spans"]}
        assert by["execute_tool read_skill"] == "xlsx" and by["agent.run"] is None
        assert c.get(f"/api/traces/{B}").json()["skills_used"] == ["pptx", "docx"]  # 시작 순서, 중복 제거
        row = c.get("/api/traces").json()[0]
        assert "skills_used" not in row and "skill" not in row
