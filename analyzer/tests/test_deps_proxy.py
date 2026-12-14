"""패키지 의존성 탭: Tracer 가 /api/deps/* 를 따로 도는 depmap 에 넘겨준다."""
import httpx
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from fastapi.testclient import TestClient

from tracer.deps_proxy import build_router


def _depmap() -> FastAPI:
    d = FastAPI()

    @d.get("/api/overview")
    def overview():
        return {"projects": [{"id": "deep-cowork-ai"}]}

    @d.get("/api/graph/{pid}")
    def graph(pid: str, request: Request):
        return {"pid": pid, "query": dict(request.query_params)}

    @d.get("/api/package/{name}")
    def package(name: str):
        return JSONResponse({"detail": name}, 404)

    @d.post("/api/refresh")
    def refresh():
        return {"refreshed": True}

    return d


def _client(transport: httpx.AsyncBaseTransport) -> TestClient:
    app = FastAPI()
    app.include_router(build_router(base_url="http://depmap", transport=transport))
    return TestClient(app)


def test_forwards_path_and_query():
    c = _client(httpx.ASGITransport(app=_depmap()))
    assert c.get("/api/deps/overview").json() == {"projects": [{"id": "deep-cowork-ai"}]}
    r = c.get("/api/deps/graph/deep-cowork-ai", params={"focus": "aiohttp", "depth": "2"})
    assert r.json() == {"pid": "deep-cowork-ai", "query": {"focus": "aiohttp", "depth": "2"}}


def test_passes_depmap_status_through():
    r = _client(httpx.ASGITransport(app=_depmap())).get("/api/deps/package/nope")
    assert r.status_code == 404 and r.json() == {"detail": "nope"}


def test_only_reads_are_forwarded():
    # 이번 단계는 보기 전용: 새로 고침·묶음 계산(POST)은 넘기지 않는다
    assert _client(httpx.ASGITransport(app=_depmap())).post("/api/deps/refresh").status_code == 405


def test_depmap_down_gives_503_with_status():
    def refuse(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("refused", request=request)

    r = _client(httpx.MockTransport(refuse)).get("/api/deps/overview")
    assert r.status_code == 503 and r.json() == {"detail": {"status": "depmap_down"}}


def test_depmap_timeout_gives_504():
    def slow(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("slow", request=request)

    r = _client(httpx.MockTransport(slow)).get("/api/deps/overview")
    assert r.status_code == 504 and r.json() == {"detail": {"status": "depmap_timeout"}}


def test_tracer_app_serves_deps_route(tmp_path, monkeypatch):
    monkeypatch.setenv("DEPMAP_URL", "http://127.0.0.1:9")  # 닫힌 포트: 꺼진 depmap
    from main import create_app
    from tests.test_api import FakeStore
    with TestClient(create_app(store=FakeStore([]), web_dir=tmp_path / "none")) as c:
        assert c.get("/api/deps/overview").json() == {"detail": {"status": "depmap_down"}}


def test_tracer_serves_depmap_graph_assets(tmp_path):
    # 탭이 depmap 의 그래프 그리기(graph.js·d3)를 복사하지 않고 그대로 쓴다. 읽기만 한다
    web, deps = tmp_path / "web", tmp_path / "deps"
    (deps / "vendor").mkdir(parents=True)
    web.mkdir()
    (web / "index.html").write_text("<!doctype html><title>Tracer</title>")
    (deps / "graph.js").write_text("window.DepGraph = {};")
    (deps / "vendor" / "d3-zoom.min.js").write_text("// d3")
    (deps / "index.html").write_text("depmap 화면")
    (deps / "CONTRACT.md").write_text("API 문서")
    from main import create_app
    from tests.test_api import FakeStore
    with TestClient(create_app(store=FakeStore([]), web_dir=web, deps_web_dir=deps)) as c:
        assert c.get("/deps-assets/graph.js").text == "window.DepGraph = {};"
        assert c.get("/deps-assets/vendor/d3-zoom.min.js").status_code == 200
        assert c.put("/deps-assets/graph.js").status_code == 405
        assert c.get("/").status_code == 200  # 화면은 그대로 / 에
        # 탭에 필요한 graph.js·d3 만 연다. depmap 자체 화면·문서는 열지 않는다
        assert c.get("/deps-assets/index.html").status_code == 404
        assert c.get("/deps-assets/CONTRACT.md").status_code == 404


def test_default_deps_assets_point_to_depmap_web():
    from main import DEFAULT_DEPS_WEB_DIR
    assert (DEFAULT_DEPS_WEB_DIR / "graph.js").is_file()


def test_paths_outside_depmap_api_are_refused():
    # %2F 가 / 로 풀린 뒤 .. 가 정리되면 depmap 의 /api 밖(문서·화면)까지 닿는다. 넘기기 전에 막는다
    seen: list[str] = []

    def record(request: httpx.Request) -> httpx.Response:
        seen.append(request.url.path)
        return httpx.Response(200, json={})

    c = _client(httpx.MockTransport(record))
    for p in ["..%2F..%2Fopenapi.json", "%2e%2e/docs", "..%2Fstatic%2Findex.html", "%2e/overview", "overview%00", "overview%7F", "..%3F", "..%23", "..%3Fx=1", "x/..%23/..%23"]:
        assert c.get(f"/api/deps/{p}").status_code == 404, p
    assert seen == []
