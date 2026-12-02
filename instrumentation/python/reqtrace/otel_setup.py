"""TracerProvider 설정. OTEL_TRACING_ENABLED=true 일 때만 동작한다.

내보내기 주소·서비스 이름은 OpenTelemetry 표준 환경 변수(OTEL_EXPORTER_OTLP_ENDPOINT,
OTEL_SERVICE_NAME)를 그대로 따른다. gunicorn 처럼 fork 하는 서버는 워커마다 앱을 만들 때
불러야 내보내기 스레드가 워커 안에 생긴다.
"""

from __future__ import annotations

import logging
import os

from opentelemetry import trace
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor, SimpleSpanProcessor, SpanExporter

logger = logging.getLogger(__name__)

_INSTRUMENTATION_NAME = "reqtrace"
_provider: TracerProvider | None = None


def tracing_enabled() -> bool:
    return os.getenv("OTEL_TRACING_ENABLED", "").strip().lower() == "true"


def get_tracer() -> trace.Tracer:
    """setup_tracing 이 만든 provider 의 tracer. 설정 전이면 전역(기본은 아무것도 안 남김)."""
    if _provider is not None:
        return _provider.get_tracer(_INSTRUMENTATION_NAME)
    return trace.get_tracer(_INSTRUMENTATION_NAME)


def setup_tracing(app=None, exporter: SpanExporter | None = None) -> TracerProvider | None:
    """provider 를 만들고 FastAPI·httpx·requests 자동 계측을 켠다. 꺼져 있으면 None.

    exporter 를 넘기면(테스트) 바로 내보내고, 없으면 OTLP HTTP 로 묶어서 보낸다.
    """
    global _provider
    if not tracing_enabled():
        return None

    provider = TracerProvider(resource=Resource.create())
    if exporter is not None:
        provider.add_span_processor(SimpleSpanProcessor(exporter))
    else:
        from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter

        provider.add_span_processor(BatchSpanProcessor(OTLPSpanExporter()))
    _provider = provider
    trace.set_tracer_provider(provider)  # 이미 설정돼 있으면 OTel 이 경고만 남기고 무시한다

    if app is not None:
        _instrument_web(app, provider)
    logger.info("[reqtrace] tracing on | service=%s", provider.resource.attributes.get("service.name"))
    return provider


def _instrument_web(app, provider: TracerProvider) -> None:
    try:
        from opentelemetry.instrumentation.fastapi import FastAPIInstrumentor

        # SSE 는 조각마다 send span 이 생겨 trace 가 묻힌다. 서버 span 하나만 남긴다.
        FastAPIInstrumentor.instrument_app(app, tracer_provider=provider, exclude_spans=["send", "receive"])
    except ImportError:
        logger.warning("[reqtrace] opentelemetry-instrumentation-fastapi 없음, 서버 span 생략")
    for module, cls in (("opentelemetry.instrumentation.httpx", "HTTPXClientInstrumentor"),
                        ("opentelemetry.instrumentation.requests", "RequestsInstrumentor")):
        try:
            instrumentor = getattr(__import__(module, fromlist=[cls]), cls)()
        except ImportError:
            continue
        if not instrumentor.is_instrumented_by_opentelemetry:
            instrumentor.instrument(tracer_provider=provider)
