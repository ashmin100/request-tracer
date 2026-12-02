"""임의의 span 트리(속성 빠짐·타입 엉킴·순환 부모 포함)에서 규칙 엔진이 예외 없이 끝나는지."""

from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

from tracer.baseline import Baseline
from tracer.model import Event, MetricPoint, Span, Trace
from tracer.rules import run_rules

NAMES = ["POST /chat", "agent.prepare", "agent.run", "chat qwen", "chat gpt", "execute_tool read_file",
         "execute_tool analyze_table", "subagent research", "parse pptx", "file.download", "es.write",
         "es.search", "stream.hold", "SELECT users", "GET"]
ATTR_KEYS = ["gen_ai.request.model", "gen_ai.provider.name", "gen_ai.system", "gen_ai.usage.input_tokens",
             "gen_ai.usage.output_tokens", "gen_ai.tool.name", "gen_ai.response.finish_reasons", "app.agent.layer",
             "app.llm.ttft_ms", "app.llm.tokens_per_sec", "app.llm.queue_wait_ms", "app.file.ext", "app.file.bytes",
             "app.file.chars", "app.input.images", "app.input.image_max_bytes", "app.guard.retry_count",
             "app.tool.status", "app.tool.output_chars", "app.es.target", "app.request.chars", "app.redacted.count",
             "db.system", "server.address", "http.request.method"]
EVENT_NAMES = ["first_token", "guard.retry", "tool.error_swallowed", "stream.first_chunk_to_user", "exception"]

values = st.one_of(
    st.none(), st.booleans(), st.integers(-10**12, 10**12),
    st.floats(allow_nan=True, allow_infinity=True), st.text(max_size=20),
    st.sampled_from(["main", "in_tool", "error", "ok", "tool_calls", "pptx", "vllm", "openai"]),
    st.lists(st.text(max_size=5), max_size=3),
)
T0 = 1_700_000_000_000_000


@st.composite
def traces(draw):
    n = draw(st.integers(1, 14))
    ids = [f"s{i}" for i in range(n)]
    spans = []
    for i in range(n):
        start = T0 + draw(st.integers(0, 200_000_000))
        parent = draw(st.one_of(st.none(), st.sampled_from(ids + ["missing"])))
        events = [
            Event(name=draw(st.sampled_from(EVENT_NAMES)), ts_us=start + draw(st.integers(-1_000_000, 200_000_000)),
                  attrs=draw(st.dictionaries(st.sampled_from(["reason", "retry_no", "exception.type"]), values, max_size=2)))
            for _ in range(draw(st.integers(0, 3)))
        ]
        spans.append(Span(
            span_id=ids[i], parent_id=parent, trace_id="t", name=draw(st.sampled_from(NAMES)),
            service=draw(st.sampled_from(["aichatter", "demo-spring", "demo-front"])),
            kind=draw(st.sampled_from(["server", "client", "internal"])),
            start_us=start, duration_us=draw(st.integers(0, 200_000_000)),
            attrs=draw(st.dictionaries(st.sampled_from(ATTR_KEYS), values, max_size=8)),
            events=events, error=draw(st.booleans()),
            error_message=draw(st.one_of(st.none(), st.sampled_from(
                ["timeout", "context length 1 > 2", "maximum context length", "boom", ""]))),
        ))
    return Trace(trace_id="t", spans=spans)


metrics = st.lists(st.builds(
    MetricPoint, ts_us=st.integers(T0, T0 + 200_000_000), running=st.floats(0, 50), waiting=st.floats(0, 50),
    source=st.sampled_from(["vllm", "trace_estimate"])), max_size=5)


@settings(max_examples=400, deadline=None, suppress_health_check=[HealthCheck.too_slow])
@given(t=traces(), history=st.lists(traces(), max_size=6), ms=metrics)
def test_run_rules_never_raises_and_points_to_real_spans(t, history, ms):
    baseline = Baseline.from_traces(history)
    causes = run_rules(t, baseline, ms, strict=True)
    ids = {s.span_id for s in t.spans}
    assert all(c.span_id in ids for c in causes)
    assert all(c.message for c in causes)
