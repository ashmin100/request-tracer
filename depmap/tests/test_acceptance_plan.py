"""이슈 28 사전 조사(커밋 23d39b13, 2026-11-16 해석)의 "설치 가능 여부" 표를 다시 만든다.

PyPI 에 접속하므로 DEPMAP_NETWORK=1 일 때만 돈다. 작업은 work/ 아래 복사본에서만 한다.
"""
import os
from pathlib import Path

import pytest

from depmap.plan import plan

REPO = Path("/src/aichatter-fastapi-web-ai")
COMMIT = "23d39b13"
DATE = "2026-11-17"

pytestmark = pytest.mark.skipif(os.environ.get("DEPMAP_NETWORK") != "1" or not (REPO / ".git").exists(),
                                reason="DEPMAP_NETWORK=1 일 때만(PyPI 접속)")


def run(*targets):
    return plan(REPO, COMMIT, list(targets), exclude_newer=DATE)


def test_aiohttp_needs_yarl_pin_released():
    r = run("aiohttp==3.14.4")
    assert r.ok
    assert r.relaxed == ["yarl"]
    assert r.diff.changed["aiohttp"] == ("3.13.2", "3.14.4")
    assert r.diff.changed["yarl"] == ("1.22.0", "1.25.1")


def test_langchain_moves_langgraph_family():
    r = run("langchain==1.3.9")
    assert r.ok and "langgraph" in r.relaxed
    assert r.diff.changed["langgraph"][1] == "1.2.22"
    assert {"langgraph-checkpoint", "langgraph-prebuilt", "langgraph-sdk"} <= set(r.diff.changed)


def test_pillow_13_is_blocked_by_pandasai():
    r = run("pillow==13.0.0")
    assert not r.ok
    assert any(who.startswith("pandasai") and "pillow" in req for who, req in r.blockers)


def test_starlette_moves_fastapi():
    r = run("starlette==1.3.1")
    assert r.ok and "fastapi" in r.relaxed
    assert "fastapi" in r.diff.changed
