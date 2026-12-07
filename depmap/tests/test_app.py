"""API — 실제 대상 저장소와 받아 둔 OSV 덤프로 확인한다(외부 접속 없음)."""
import os
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

ROOT = Path(__file__).parents[1]
pytestmark = pytest.mark.skipif(not (ROOT / "data/osv/PyPI/all.zip").exists()
                                or not Path("/src/aichatter-fastapi-web-ai/.git").exists(),
                                reason="OSV 덤프 또는 대상 저장소 없음")


@pytest.fixture(scope="module")
def client(tmp_path_factory):
    os.environ["DEPMAP_STATE_DIR"] = str(tmp_path_factory.mktemp("state"))
    from depmap.app import create_app
    with TestClient(create_app()) as c:
        yield c


def test_overview_lists_projects_with_commits(client):
    ov = client.get("/api/overview").json()
    ids = {p["id"] for p in ov["projects"]}
    assert ids == {"deep-cowork-ai", "tracer-analyzer", "tracer-instrumentation"}
    dc = next(p for p in ov["projects"] if p["id"] == "deep-cowork-ai")
    assert len(dc["commit"]) == 8 and dc["packages"] > 200 and dc["vulnerable"] >= 9
    assert dc["new_findings"] == 0           # 첫 실행은 기준선이라 새 항목으로 세지 않는다


def test_package_view_shows_parents_imports_findings(client):
    pkg = client.get("/api/package/yarl").json()
    dc = next(u for u in pkg["usages"] if u["project"] == "deep-cowork-ai")
    assert {p["name"] for p in dc["parents"]} == {"deepcowork", "aiohttp"}
    assert dc["constraint"] == "==1.22.0" and dc["scope"] == "runtime"
    assert len(dc["imports"]) == 2


def test_package_name_is_normalized_and_unknown_is_404(client):
    assert client.get("/api/package/PyJWT").status_code == 200
    assert client.get("/api/package/no-such-package-xyz").status_code == 404


def test_graph_neighbourhood(client):
    g = client.get("/api/graph/deep-cowork-ai", params={"focus": "yarl", "depth": 1}).json()
    names = {n["name"] for n in g["nodes"]}
    assert {"yarl", "aiohttp", "deepcowork"} <= names
    assert all(e["source"] in {n["id"] for n in g["nodes"]} for e in g["edges"])


def test_full_graph_and_vulnerable_list(client):
    g = client.get("/api/graph/deep-cowork-ai").json()
    assert len(g["nodes"]) > 200
    vulns = client.get("/api/vulnerable").json()
    assert any(v["name"] == "aiohttp" for v in vulns)
    assert all(v["findings"] for v in vulns)


def test_search(client):
    names = [r["name"] for r in client.get("/api/search", params={"q": "lang"}).json()]
    assert "langchain" in names and "langgraph" in names
