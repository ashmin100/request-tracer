from fastapi import FastAPI
from fastapi.testclient import TestClient
from opentelemetry.trace import SpanKind

from reqtrace import setup_tracing


def _app():
    app = FastAPI()

    @app.get("/healthz")
    def healthz():
        return {"ok": True}

    return app


def test_disabled_by_default_does_nothing(monkeypatch, exporter):
    monkeypatch.delenv("OTEL_TRACING_ENABLED", raising=False)
    app = _app()
    assert setup_tracing(app, exporter=exporter) is None
    TestClient(app).get("/healthz")
    assert exporter.get_finished_spans() == ()


def test_enabled_records_server_span_with_service_name(monkeypatch, exporter):
    monkeypatch.setenv("OTEL_TRACING_ENABLED", "true")
    monkeypatch.setenv("OTEL_SERVICE_NAME", "aichatter")
    app = _app()
    provider = setup_tracing(app, exporter=exporter)
    assert provider is not None
    TestClient(app).get("/healthz")
    server = [s for s in exporter.get_finished_spans() if s.kind == SpanKind.SERVER]
    assert len(server) == 1
    assert server[0].resource.attributes["service.name"] == "aichatter"
