"""analyzer 진입점: 분석 API + web/ 정적 화면. `uvicorn main:app --port 8104`."""

from __future__ import annotations

import logging
import os
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles

from tracer.api import Analyzer, build_router
from tracer.metrics import MetricsCollector
from tracer.store import JaegerTraceStore, TraceStore

DEFAULT_WEB_DIR = Path(__file__).resolve().parent.parent / "web"

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")


def create_app(store: TraceStore | None = None, web_dir: Path | None = None) -> FastAPI:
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

    app = FastAPI(title="요청 추적기 분석 API", lifespan=lifespan)
    app.state.analyzer = Analyzer(store, collector)
    app.include_router(build_router())
    web = web_dir or Path(os.getenv("TRACER_WEB_DIR", DEFAULT_WEB_DIR))
    if web.is_dir():  # web/ 은 다른 갈래가 만든다. 있으면 / 에 붙인다
        app.mount("/", StaticFiles(directory=web, html=True), name="web")
    return app


app = create_app()
