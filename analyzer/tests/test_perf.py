"""요청 수가 늘어도 원인 계산이 요청 수 제곱으로 느려지지 않는지."""

import time

from tests.factory import llm, sp, tr, us
from tests.test_api import FakeStore
from tracer.api import Analyzer
from tracer.metrics import estimate_from_traces


def synthetic(n: int):
    out = []
    for i in range(n):
        t0 = i * 3.6  # 1시간에 1000건
        out.append(tr(
            sp("POST /chat", t0, t0 + 20, id=f"r{i}", kind="server"),
            sp("agent.run", t0 + 0.1, t0 + 20, id=f"run{i}", parent=f"r{i}"),
            llm(t0 + 1, t0 + 6, parent=f"run{i}", ft=t0 + 1.5, id=f"l{i}a"),
            llm(t0 + 8, t0 + 19, parent=f"run{i}", ft=t0 + 9, id=f"l{i}b"),
            trace_id=f"{i:032x}",
        ))
    return out


async def test_causes_for_1000_traces_under_3s():
    traces = synthetic(1000)
    a = Analyzer(FakeStore(traces))
    await a.baseline()  # 평소 값 계산은 따로 잰다(캐시됨)
    t = time.perf_counter()
    causes = await a.causes_for(traces)
    assert len(causes) == 1000
    assert time.perf_counter() - t < 3.0


def test_estimate_unchanged_by_far_away_traces():
    traces = synthetic(50)
    lo, hi = traces[10].start_us, traces[10].end_us
    near = estimate_from_traces(traces[5:16], lo, hi, 1_000_000)
    assert estimate_from_traces(traces, lo, hi, 1_000_000) == near
    assert max(p.running for p in near) >= 1 and us(0) < lo
