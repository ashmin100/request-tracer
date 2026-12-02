import asyncio
import uuid

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from reqtrace import SpanBuilder, faults
from tests.conftest import by_name


@pytest.fixture
def sleeps(monkeypatch):
    calls = []

    async def fake_sleep(s):
        calls.append(s)

    monkeypatch.setattr(faults.asyncio, "sleep", fake_sleep)
    return calls


def test_switch_off_ignores_header(monkeypatch):
    monkeypatch.delenv("TRACER_FAULTS_ENABLED", raising=False)
    assert faults.active_fault({"X-Fault": "slow_llm"}) is None


def test_switch_on_reads_header_case_insensitive(monkeypatch):
    monkeypatch.setenv("TRACER_FAULTS_ENABLED", "true")
    assert faults.active_fault({"x-fault": "Slow_LLM "}) == "slow_llm"
    assert faults.active_fault({"X-Fault": "nope"}) is None
    assert faults.active_fault({}) is None
    assert faults.active_fault([(b"x-fault", b"hold")]) == "hold"


async def test_fault_sleep_only_for_bound_fault(sleeps):
    faults.bind_fault("hold")
    assert await faults.fault_sleep("hold", 2) == 2
    assert await faults.fault_sleep("usage_wait", 15) == 0
    assert sleeps == [2]
    faults.bind_fault(None)


async def test_fault_sleep_inside_run_only_skips_outside_langchain(sleeps):
    faults.bind_fault("usage_wait")
    assert await faults.fault_sleep("usage_wait", 15, inside_run_only=True) == 0
    faults.bind_fault(None)


def test_raise_if(monkeypatch):
    faults.bind_fault("tool_fail")
    with pytest.raises(RuntimeError):
        faults.raise_if("tool_fail", RuntimeError("재현"))
    faults.raise_if("hold", RuntimeError("안 남"))
    faults.bind_fault(None)


def test_middleware_binds_fault_per_request(monkeypatch):
    monkeypatch.setenv("TRACER_FAULTS_ENABLED", "true")
    app = FastAPI()

    @app.get("/f")
    async def f():
        return {"fault": faults.current_fault()}

    app.add_middleware(faults.FaultMiddleware)
    c = TestClient(app)
    assert c.get("/f", headers={"X-Fault": "queue"}).json() == {"fault": "queue"}
    assert c.get("/f").json() == {"fault": None}


async def test_callback_queue_waits_and_annotates_llm_span(tracer, exporter, sleeps):
    sb = SpanBuilder(tracer=tracer)
    run_id = uuid.uuid4()
    sb.observe({"event": "on_chat_model_start", "run_id": str(run_id), "parent_ids": [], "name": "q",
                "data": {}, "metadata": {"ls_model_name": "q"}})
    faults.bind_fault("queue")
    h = faults.FaultCallbackHandler()
    await h.on_chat_model_start({}, [[]], run_id=run_id)
    sb.close_all()
    faults.bind_fault(None)
    assert sleeps == [7]
    assert by_name(exporter.get_finished_spans(), "chat q")[0].attributes["app.llm.queue_wait_ms"] == 7000


async def test_callback_no_first_token_raises_timeout(sleeps):
    faults.bind_fault("no_first_token")
    h = faults.FaultCallbackHandler()
    with pytest.raises(TimeoutError):
        await h.on_chat_model_start({}, [[]], run_id=uuid.uuid4())
    assert sleeps == [130]
    # 첫 호출만 막는다
    await h.on_chat_model_start({}, [[]], run_id=uuid.uuid4())
    faults.bind_fault(None)


async def test_callback_slow_llm_doubles_token_gap(sleeps, monkeypatch):
    clock = iter([10.0, 10.5])
    monkeypatch.setattr(faults, "_now", lambda: next(clock))
    faults.bind_fault("slow_llm")
    h = faults.FaultCallbackHandler()
    rid = uuid.uuid4()
    await h.on_llm_new_token("a", run_id=rid)
    await h.on_llm_new_token("b", run_id=rid)
    faults.bind_fault(None)
    assert sleeps == [0.5]


async def test_callback_does_nothing_without_fault(sleeps):
    faults.bind_fault(None)
    h = faults.FaultCallbackHandler()
    await h.on_chat_model_start({}, [[]], run_id=uuid.uuid4())
    await h.on_llm_new_token("a", run_id=uuid.uuid4())
    assert sleeps == []
