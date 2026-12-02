"""사용자가 중단한 요청은 오류로 세지 않는다."""

import pytest
from fastapi.testclient import TestClient

from main import create_app
from tests.factory import ev, sp, tr
from tests.rules.conftest import only
from tests.test_api import FakeStore
from tracer.baseline import Baseline
from tracer.errors import group_errors
from tracer.rules import run_rules
from tracer.spans import is_cancelled

CAN = "c" * 32
OK = "d" * 32


def cancelled_by_attr(tid=CAN):
    return tr(
        sp("POST /chat", 0, 5, id=f"{tid}r", kind="server", error=True, msg="500",
           attrs={"app.request.cancelled": True}),
        sp("execute_tool x", 1, 3, id=f"{tid}t", parent=f"{tid}r", error=True, msg="boom"),
        trace_id=tid,
    )


def old_cancel(exc="asyncio.CancelledError"):
    return tr(
        sp("POST /chat", 0, 5, id="r", kind="server", error=True, msg="GeneratorExit"),
        sp("chat qwen", 1, 3, id="l", parent="r", kind="client", error=True,
           events=[ev("exception", 3, **{"exception.type": exc})]),
        trace_id=CAN,
    )


@pytest.mark.parametrize("t, expected", [
    (cancelled_by_attr(), True),
    (tr(sp("POST /chat", 0, 5, events=[ev("request.cancelled", 4)])), True),
    (tr(sp("POST /chat", 0, 5, attrs={"app.request.cancelled": "true"})), True),
    (old_cancel(), True),
    (old_cancel("GeneratorExit"), True),
    (tr(sp("POST /chat", 0, 5, error=True, msg="ValueError")), False),
    (tr(sp("POST /chat", 0, 5, attrs={"app.request.cancelled": False})), False),
])
def test_is_cancelled(t, expected):
    assert is_cancelled(t) is expected


def test_cancelled_excluded_from_error_groups_and_c4():
    t = cancelled_by_attr()
    assert group_errors([t], {}) == []
    assert only(run_rules(t, Baseline({}), []), "C4") == []
    assert only(run_rules(old_cancel(), Baseline({}), []), "C4") == []


def test_api_marks_cancelled_and_excludes_from_error_rates():
    ok = tr(sp("POST /chat", 10, 12, id="okr", kind="server"), trace_id=OK)
    with TestClient(create_app(store=FakeStore([cancelled_by_attr(), ok]), web_dir=None)) as c:
        rows = {r["trace_id"]: r for r in c.get("/api/traces").json()}
        assert rows[CAN]["cancelled"] is True and rows[OK]["cancelled"] is False
        assert c.get(f"/api/traces/{CAN}").json()["cancelled"] is True
        o = c.get("/api/overview").json()
        assert o["error_requests"] == 0 and o["error_ratio"] == 0.0
        assert all(s["error_rate"] == 0 for s in o["services"])
        assert all(n["error_ratio"] == 0 for n in c.get("/api/service-map").json()["nodes"])
        assert all(s["error_ratio"] == 0 for s in c.get("/api/stats/spans").json())
        assert c.get("/api/errors").json() == []
        assert {g["handling"] for g in c.get("/api/errors", params={"cancelled": True}).json()} == {"cancelled"}
