"""실제 저장소(고정 커밋)에서 import 위치를 찾는다. 대응표는 /opt/venv 를 읽기만 한다."""
from pathlib import Path

import pytest

from depmap.imports import installed_owners, map_to_distributions, python_sources_at, find_imports, top_level_names

REPO = Path("/src/aichatter-fastapi-web-ai")
COMMIT = "0862e37f"   # develop_104, 보안 패키지 업데이트 이후
PY = Path("/opt/venv/bin/python")

pytestmark = pytest.mark.skipif(not (REPO / ".git").exists() or not PY.exists(), reason="로컬 사본 또는 /opt/venv 없음")


@pytest.fixture(scope="module")
def by_dist():
    files = python_sources_at(REPO, COMMIT)
    sites = find_imports(files, local_names=top_level_names(files))
    return map_to_distributions(sites, installed_owners(PY))


def test_yarl_import_sites(by_dist):
    got = sorted((s.path, s.line) for s in by_dist["yarl"])
    assert got == [("services/deepagent/tools/web_search.py", 12),
                   ("services/websearch/weblink/jina_search.py", 4)]


def test_import_name_differs_from_distribution(by_dist):
    assert "pillow" in by_dist          # import PIL
    assert all(s.module == "PIL" for s in by_dist["pillow"])


def test_shared_namespace_not_inflated(by_dist):
    # google·langgraph 는 여러 배포가 나눠 쓰는 이름이다. 하위 모듈로 가려 부풀리지 않는다
    genai = {(s.path, s.line) for s in by_dist.get("google-genai", [])}
    proto = {(s.path, s.line) for s in by_dist.get("protobuf", [])}
    assert genai and not (genai & proto)
    graph = {(s.path, s.line) for s in by_dist.get("langgraph", [])}
    prebuilt = {(s.path, s.line) for s in by_dist.get("langgraph-prebuilt", [])}
    assert len(prebuilt) < len(graph)
