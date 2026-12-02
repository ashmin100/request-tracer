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
    assert round(b.value("duration:ai-server:agent.prepare")[0], 3) == 800.0


def test_error_and_4xx_5xx_spans_excluded_from_samples():
    traces = []
    for i in range(5):
        traces.append(tr(
            sp("POST /chat", 0, 10, attrs={"http.response.status_code": 200}),
            sp("POST /chat", 0, 0.01, attrs={"http.response.status_code": 401}),
            sp("POST /chat", 0, 0.02, attrs={"http.status_code": "503"}),
            sp("POST /chat", 0, 0.03, error=True),
            trace_id=f"t{i}",
        ))
    b = Baseline.from_traces(traces)
    assert b.samples["duration:ai-server:POST /chat"] == [10000.0] * 5


def test_outgoing_calls_keyed_by_target():
    from tracer.spans import duration_key

    a = sp("POST", 0, 1, kind="client", attrs={"server.address": "127.0.0.1", "server.port": 8101})
    b = sp("POST", 0, 1, kind="client", attrs={"url.full": "http://127.0.0.1:18101/api/chat/text-stream"})
    c = sp("GET", 0, 1, kind="client", attrs={"http.url": "https://api.example.com/v1/x"})
    d = sp("POST", 0, 1, kind="client")
    srv = sp("POST /chat", 0, 1, kind="server", attrs={"server.address": "127.0.0.1", "server.port": 8101})
    assert duration_key(a) == "duration:ai-server:POST@127.0.0.1:8101"
    assert duration_key(b) == "duration:ai-server:POST /api/chat/text-stream@127.0.0.1:18101"
    assert duration_key(c) == "duration:ai-server:GET /v1/x@api.example.com:443"
    assert duration_key(d) == "duration:ai-server:POST"
    assert duration_key(srv) == "duration:ai-server:POST /chat"


def test_outgoing_calls_keyed_by_path_when_name_is_bare_method():
    # HTTP 클라이언트 구간은 이름이 메서드뿐이라, 같은 서버의 다른 API 시간이 한 묶음으로 섞이지 않게 경로까지 넣는다
    from tracer.spans import duration_key, display_name

    chat = sp("POST", 0, 1, kind="client", attrs={"url.full": "http://127.0.0.1:8101/api/chat/text-stream"})
    title = sp("POST", 0, 1, kind="client", attrs={"url.full": "http://127.0.0.1:8101/api/chat/chattitle-generate?x=1"})
    by_id = sp("GET", 0, 1, kind="client", attrs={"url.full": "http://es:9200/idx/_doc/9ac620de1f2e4b7c8d9e0f1a2b3c4d5e"})
    named = sp("execute_tool summary", 0, 1, kind="client", attrs={"url.full": "http://127.0.0.1:8101/a"})
    assert duration_key(chat) == "duration:ai-server:POST /api/chat/text-stream@127.0.0.1:8101"
    assert duration_key(title) == "duration:ai-server:POST /api/chat/chattitle-generate@127.0.0.1:8101"
    assert duration_key(by_id) == "duration:ai-server:GET /idx/_doc/{id}@es:9200"
    assert duration_key(named) == "duration:ai-server:execute_tool summary@127.0.0.1:8101"
    assert display_name(chat) == "POST /api/chat/text-stream"
    assert display_name(named) == "execute_tool summary"
