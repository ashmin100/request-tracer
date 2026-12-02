from tests.factory import base_spans, llm, sp, tr
from tracer.baseline import Baseline, load_config


def test_fewer_than_min_samples_uses_config_default():
    b = Baseline({"tps:qwen": [40.0, 41.0, 42.0, 43.0]})
    value, source = b.value("tps:qwen", "tps")
    assert value == load_config()["defaults"]["tps"]
    assert source == "default"


def test_median_when_enough_samples():
    b = Baseline({"tps:qwen": [10, 20, 30, 40, 50, 1000]})
    assert b.value("tps:qwen", "tps") == (35.0, "data")


def test_no_samples_no_default_returns_none():
    assert Baseline({}).value("duration:x:y") == (None, "none")


def test_from_traces_collects_tps_duration_and_parse_rate():
    traces = []
    for i in range(5):
        traces.append(
            tr(
                *base_spans(),
                llm(1, 6, out=400, ft=2),  # 400 / 4s = 100 tok/s
                sp("agent.prepare", 0.1, 0.9, parent="run"),
                sp("parse pptx", 1, 3, parent="run", attrs={"app.file.ext": "pptx", "app.file.bytes": 4 * 1024 * 1024}),
                trace_id=f"t{i}",
            )
        )
    b = Baseline.from_traces(traces)
    assert b.value("tps:qwen", "tps") == (100.0, "data")
    assert b.value("parse_s_per_mb:pptx", "parse_s_per_mb")[0] == 0.5
    assert round(b.value("duration:aichatter:agent.prepare")[0], 3) == 800.0
