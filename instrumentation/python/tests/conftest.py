import pytest
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import SimpleSpanProcessor
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter


@pytest.fixture(autouse=True)
def _no_inflight_markers(monkeypatch):
    """다른 테스트가 끝난 span 수를 세므로 기본은 진행 중 표시를 끈다. 표시 테스트가 직접 켠다."""
    monkeypatch.setenv("TRACE_INFLIGHT_MARKERS", "false")


@pytest.fixture
def exporter():
    return InMemorySpanExporter()


@pytest.fixture
def tracer(exporter):
    provider = TracerProvider()
    provider.add_span_processor(SimpleSpanProcessor(exporter))
    return provider.get_tracer("test")


def by_name(spans, name):
    found = [s for s in spans if s.name == name]
    assert found, f"{name} 없음: {[s.name for s in spans]}"
    return found
