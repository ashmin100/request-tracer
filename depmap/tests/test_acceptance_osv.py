"""실제 잠금 파일과 받아 둔 OSV PyPI 덤프로 대조한다. 기대값은 이슈 28 업데이트 대상 표(pip-audit 기반)와 보안 패키지 업데이트 MR 의 결과다.

공지 데이터는 계속 늘어나므로 건수가 아니라 "영향 있음으로 잡히는가"만 본다.
"""
from pathlib import Path

import pytest

from depmap.lock import LINUX_X86_64, parse_lock
from depmap.osv import load_advisories, scan
from depmap.source import read_at

REPO = Path("/src/aichatter-fastapi-web-ai")
COMMIT = "0862e37f"   # develop_104, 보안 패키지 업데이트 이후
ZIP = Path(__file__).parents[1] / "data/osv/PyPI/all.zip"

pytestmark = pytest.mark.skipif(not (REPO / ".git").exists() or not ZIP.exists(), reason="로컬 사본 또는 OSV 덤프 없음")


@pytest.fixture(scope="module")
def flagged():
    lock = parse_lock(read_at(REPO, COMMIT, "uv.lock"))
    findings = scan(load_advisories(ZIP), lock.reachable(LINUX_X86_64))
    return {node.name for node, _ in findings}


def test_updated_packages_are_no_longer_flagged(flagged):
    updated = {"pyjwt", "restrictedpython", "python-multipart", "aiohttp", "cryptography"}
    assert not updated & flagged, updated & flagged


def test_remaining_issue28_packages_are_flagged(flagged):
    remaining = {"pillow", "pypdf", "starlette", "unstructured"}
    assert remaining <= flagged, remaining - flagged


def test_non_linux_packages_are_not_scanned(flagged):
    assert "ocrmac" not in flagged
