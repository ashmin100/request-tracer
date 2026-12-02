import httpx

from tests.factory import llm, sp, tr, us
from tracer.metrics import MetricsCollector, estimate_from_traces, parse_prometheus

PROM = """# HELP vllm:num_requests_running Number of requests in model execution batches.
# TYPE vllm:num_requests_running gauge
vllm:num_requests_running{engine="0",model_name="m"} 6.0
vllm:num_requests_running{engine="1",model_name="m"} 1.0
# TYPE vllm:num_requests_waiting gauge
vllm:num_requests_waiting{engine="0",model_name="m"} 2.0
vllm:num_requests_waiting_by_reason{reason="x"} 9
vllm:generation_tokens_total 1.2e+06
"""


def test_parse_prometheus_sums_label_sets():
    assert parse_prometheus(PROM) == (7.0, 2.0)
    assert parse_prometheus("garbage\n") == (None, None)


def test_estimate_running_and_waiting_from_llm_spans():
    t = tr(
        sp("POST /chat", 0, 20, id="r"),
        llm(0, 10, parent="r", ft=4),  # 0-4 대기, 4-10 처리
        llm(2, 6, parent="r", ft=3),   # 2-3 대기, 3-6 처리
        llm(5, 9, parent="r", ft=None),  # 첫 토큰 모름 → 처리 중으로
    )
    pts = estimate_from_traces([t], us(0), us(10), step_us=1_000_000)
    by = {round((p.ts_us - us(0)) / 1e6): p for p in pts}
    assert all(p.source == "trace_estimate" for p in pts)
    assert (by[1].running, by[1].waiting) == (0, 1)
    assert (by[2].running, by[2].waiting) == (0, 2)
    assert (by[5].running, by[5].waiting) == (3, 0)
    assert (by[9].running, by[9].waiting) == (1, 0)


def test_estimate_skips_external_llm():
    t = tr(sp("POST /chat", 0, 20, id="r"), llm(0, 10, parent="r", attrs={"gen_ai.provider.name": "openai"}))
    pts = estimate_from_traces([t], us(0), us(10), step_us=1_000_000, internal_providers={"vllm"})
    assert all(p.running == 0 for p in pts)


async def test_collector_scrape_and_query():
    c = MetricsCollector("http://vllm/metrics", transport=httpx.MockTransport(lambda r: httpx.Response(200, text=PROM)))
    await c.scrape_once(now_us=us(1))
    await c.scrape_once(now_us=us(6))
    pts = c.query(us(0), us(5))
    assert [(p.running, p.waiting, p.source) for p in pts] == [(7.0, 2.0, "vllm")]


async def test_collector_down_keeps_quiet():
    def boom(r):
        raise httpx.ConnectError("x")

    c = MetricsCollector("http://vllm/metrics", transport=httpx.MockTransport(boom))
    await c.scrape_once(now_us=us(1))
    assert c.query(us(0), us(5)) == []
