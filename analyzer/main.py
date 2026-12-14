"""analyzer 진입점: 분석 API + web/ 정적 화면. `uvicorn main:app --port 8104`."""

from __future__ import annotations

import logging
import os
from contextlib import asynccontextmanager
from pathlib import Path

from typing import Any

from fastapi import FastAPI
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from tracer.api import Analyzer, build_router
from tracer.metrics import MetricsCollector
from tracer.redact import redact_obj
from tracer.deps_proxy import build_router as build_deps_router
from tracer.skills.api import build_router as build_skills_router
from tracer.store import JaegerTraceStore, TraceStore

DEFAULT_WEB_DIR = Path(__file__).resolve().parent.parent / "web"
DEFAULT_DEPS_WEB_DIR = Path(__file__).resolve().parent.parent / "depmap" / "web"

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")


class RedactingJSONResponse(JSONResponse):
    """모든 API 응답을 내보내기 직전에 비밀 값을 지운다(Collector 를 거치지 않은 예전 데이터·로그 대비)."""

    def render(self, content: Any) -> bytes:
        return super().render(redact_obj(content))


class RevalidatingStaticFiles(StaticFiles):
    """화면 파일은 매번 바뀌었는지 묻게 한다(ETag 가 같으면 304). 고친 화면이 새로고침에 바로 보이도록."""

    def file_response(self, *args: Any, **kwargs: Any):
        resp = super().file_response(*args, **kwargs)
        resp.headers["Cache-Control"] = "no-cache"
        return resp


def create_app(store: TraceStore | None = None, web_dir: Path | None = None, deps_web_dir: Path | None = None) -> FastAPI:
    metrics_url = os.getenv("VLLM_METRICS_URL", "").strip()
    collector = MetricsCollector(metrics_url) if metrics_url else None
    store = store or JaegerTraceStore()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        if collector:
            collector.start()
        yield
        if collector:
            await collector.stop()
        if hasattr(store, "aclose"):
            await store.aclose()

    app = FastAPI(title="요청 추적기 분석 API", lifespan=lifespan, default_response_class=RedactingJSONResponse)
    app.state.analyzer = Analyzer(store, collector)
    app.include_router(build_router())
    app.include_router(build_skills_router())  # 스킬 점검(요청 추적과 별개)
    app.include_router(build_deps_router())  # 패키지 의존성(depmap 에 넘김)
    deps_web = deps_web_dir or DEFAULT_DEPS_WEB_DIR
    if (deps_web / "graph.js").is_file():  # 패키지 의존성 탭이 depmap 의 그래프 그리기(graph.js·d3)를 복사하지 않고 그대로 쓴다. 그 둘만 연다
        graph_js = deps_web / "graph.js"

        @app.get("/deps-assets/graph.js", include_in_schema=False)
        def deps_graph_js() -> FileResponse:
            return FileResponse(graph_js, media_type="text/javascript", headers={"Cache-Control": "no-cache"})

        app.mount("/deps-assets/vendor", RevalidatingStaticFiles(directory=deps_web / "vendor"), name="deps-assets")
    web = web_dir or Path(os.getenv("TRACER_WEB_DIR", DEFAULT_WEB_DIR))
    if web.is_dir():  # web/ 은 다른 갈래가 만든다. 있으면 / 에 붙인다
        app.mount("/", RevalidatingStaticFiles(directory=web, html=True), name="web")
    return app


app = create_app()
