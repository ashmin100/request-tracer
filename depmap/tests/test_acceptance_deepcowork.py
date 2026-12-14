"""실제 잠금 파일(Deep Cowork AI 서버, 고정 커밋)로 계획서의 1단계 수용 기준을 확인한다.

브랜치는 움직이므로 커밋을 고정한다. 로컬 사본이 없으면 건너뛴다.
"""
import json
import os
import shutil
import subprocess
from pathlib import Path

import pytest

from depmap.lock import LINUX_X86_64, parse_lock
from depmap.source import read_at

REPO = Path("/src/aichatter-fastapi-web-ai")
COMMIT = "0862e37f"   # develop_104, 보안 패키지 업데이트 이후

pytestmark = pytest.mark.skipif(not (REPO / ".git").exists(), reason="Deep Cowork AI 서버 로컬 사본 없음")


@pytest.fixture(scope="module")
def lock():
    return parse_lock(read_at(REPO, COMMIT, "uv.lock"))


def parent_names(lock, name):
    return {e.parent.name for e in lock.parents_of(name)}


def test_counts(lock):
    assert len(lock.nodes) == 270
    assert len({n.name for n in lock.nodes}) == 266
    assert sum(1 for e in lock.edges if e.parent is lock.root and e.group is None) == 75


def test_why_yarl(lock):
    assert parent_names(lock, "yarl") == {"deepcowork", "aiohttp"}
    assert lock.root_constraints["yarl"].specifier == "==1.25.1"


def test_why_single_parent(lock):
    assert parent_names(lock, "pyarrow") == {"pandasai"}
    assert parent_names(lock, "litellm") == {"pandasai-litellm"}


def test_why_pillow(lock):
    parents = parent_names(lock, "pillow")
    assert len(parents) == 17 and "deepcowork" in parents
    assert {"docling", "easyocr", "pandasai", "torchvision"} <= parents


def test_why_urllib3(lock):
    assert parent_names(lock, "urllib3") == {"elastic-transport", "requests", "selenium"}


def test_linux_excludes_macos_only(lock):
    reach = {n.name for n in lock.reachable(LINUX_X86_64)}
    assert "ocrmac" not in reach
    assert "pillow" in reach
    assert {n.version for n in lock.reachable(LINUX_X86_64) if n.name == "torch"} == {"2.12.1+cpu"}


def test_edges_match_uv_workspace_metadata(lock, tmp_path):
    """잠금 파일 형식이 바뀌어 파서가 조용히 틀리는 것을 잡는다. uv 가 읽은 간선과 같아야 한다."""
    uv = shutil.which("uv")
    if not uv:
        pytest.skip("uv 없음")
    for f in ("pyproject.toml", "uv.lock", ".python-version"):
        (tmp_path / f).write_text(read_at(REPO, COMMIT, f))
    # 전역 UV_PROJECT_ENVIRONMENT(/opt/venv)를 읽지 않도록 임시 경로로 돌린다
    env = dict(os.environ, UV_PROJECT_ENVIRONMENT=str(tmp_path / ".venv-unused"))
    out = subprocess.run([uv, "workspace", "metadata", "--frozen", "--offline", "--no-cache"],
                         cwd=tmp_path, env=env, capture_output=True, text=True, timeout=120, check=True).stdout
    res = json.loads(out)["resolution"]
    theirs = set()
    for node in res.values():
        for dep in node.get("dependencies", []):
            child = res[dep["id"]]["name"] if dep["id"] in res else dep["id"].split("==")[0].split("[")[0]
            if child != node["name"]:
                theirs.add((node["name"], child))
    ours = {(e.parent.name, e.child.name) for e in lock.edges}
    assert ours == theirs
