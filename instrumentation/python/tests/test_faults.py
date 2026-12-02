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


async def test_callback_slow_llm_delays_chunks_to_double_measured_interval(sleeps, monkeypatch):
    # 조각 0-5 가 0.1초 간격으로 오면 간격 0.1 을 재고, 조각 6 은 0.6초에 와도 1.2초까지 늦춘다
    clock = iter([0.0, 0.1, 0.2, 0.3, 0.4, 0.5, 0.6])
    monkeypatch.setattr(faults, "_now", lambda: next(clock))
    faults.bind_fault("slow_llm")
    h, rid = faults.FaultCallbackHandler(), uuid.uuid4()
    for _ in range(7):
        await h.on_llm_new_token("x", run_id=rid)
    faults.bind_fault(None)
    assert [round(s, 3) for s in sleeps] == [0.5, 0.6]


async def test_callback_does_nothing_without_fault(sleeps):
    faults.bind_fault(None)
    h = faults.FaultCallbackHandler()
    await h.on_chat_model_start({}, [[]], run_id=uuid.uuid4())
    await h.on_llm_new_token("a", run_id=uuid.uuid4())
    assert sleeps == []


async def _consume_rate(fault, tokens=60, interval=0.01):
    """모델 서버처럼 소비와 무관하게 조각을 쌓아 두는 생산자에서 콜백을 거친 소비 속도(tok/s)."""
    q = asyncio.Queue()

    async def producer():
        for i in range(tokens):
            await asyncio.sleep(interval)
            q.put_nowait(i)

    task = asyncio.create_task(producer())
    faults.bind_fault(fault)
    h, rid = faults.FaultCallbackHandler(), uuid.uuid4()
    t0 = asyncio.get_running_loop().time()
    for _ in range(tokens):
        await q.get()
        await h.on_llm_new_token("x", run_id=rid)
    elapsed = asyncio.get_running_loop().time() - t0
    faults.bind_fault(None)
    await task
    return tokens / elapsed


async def test_slow_llm_halves_rate_even_when_chunks_are_buffered():
    base = await _consume_rate(None)
    slow = await _consume_rate("slow_llm")
    assert slow <= base * 0.6, (base, slow)
