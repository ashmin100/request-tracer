"""서비스 지도의 「바뀐 점」: 기간 안 버전 바뀜, 직전 같은 길이 기간과 비교, 카드별 주소 거르기."""
import json
from pathlib import Path

from fastapi.testclient import TestClient

from main import create_app
from tests.factory import sp, tr, us
from tests.test_api import FakeStore
from tracer.service_map import build_service_map
from tracer.store import parse_otlp_traces

FIX = Path(__file__).parent / "fixtures"
LLM = {"gen_ai.provider.name": "vllm"}


def _req(tid, t0, version=None, ai_s=2.0, error=False):
    """웹 서버 → AI 서버 → 사내 모델. AI 서버 구간에만 버전을 붙인다(사내 모델 구간은 AI 서버가 보낸 것)."""
    spans = [
        sp("POST /api/chat", t0, t0 + ai_s + 1, id=f"{tid}s", service="demo-spring", kind="server",
           attrs={"http.route": "/api/chat", "http.request.method": "POST"}),
        sp("POST /chat", t0 + 0.5, t0 + 0.5 + ai_s, id=f"{tid}a", parent=f"{tid}s", kind="server", error=error),
        sp("chat qwen", t0 + 0.6, t0 + 1, id=f"{tid}l", parent=f"{tid}a", kind="client", attrs=LLM),
    ]
    if version:
        spans = [s.model_copy(update={"version": version}) if s.service == "ai-server" else s for s in spans]
    return tr(*spans, trace_id=tid)


def test_store_reads_service_version_from_resource():
    body = json.loads((FIX / "jaeger_v3_trace_error.json").read_text())
    body["result"]["resourceSpans"][0]["resource"]["attributes"].append(
        {"key": "service.version", "value": {"stringValue": "abc1234"}})
    [t] = parse_otlp_traces(body)
    assert {s.version for s in t.spans if s.service == "demo-spring"} == {"abc1234"}


def test_version_change_splits_at_first_span_of_latest_version():
    old = [_req(f"o{i}", i * 10, "v1", ai_s=1.0) for i in range(3)]
    new = [_req(f"n{i}", 100 + i * 10, "v2", ai_s=3.0, error=i == 0) for i in range(2)]
    m = build_service_map(old + new, {}, internal_providers={"vllm"})
    nodes = {n.name: n for n in m.nodes}
    v = nodes["ai-server"].change.version
    assert (v.from_, v.to, v.at_us) == ("v1", "v2", us(100.5))
    assert (v.before.calls, v.after.calls) == (3, 2)
    assert v.before.p90_ms == 1000.0 and v.after.p90_ms == 3000.0
    assert v.before.error_ratio == 0.0 and v.after.error_ratio == 0.5
    # 사내 모델 카드와 버전 없는 웹 서버 카드에는 버전 비교가 없다
    assert nodes["vllm"].change is None and nodes["demo-spring"].change is None
    assert m.compare.versions is True and m.compare.prev is False
    assert m.model_dump(by_alias=True)["nodes"][[n.name for n in m.nodes].index("ai-server")]["change"]["version"]["from"] == "v1"


def test_one_version_or_none_gives_no_version_change():
    one = build_service_map([_req("a", 0, "v1"), _req("b", 10, "v1")], {}, internal_providers={"vllm"})
    assert all(n.change is None for n in one.nodes) and one.compare.versions is True
    none = build_service_map([_req("a", 0)], {}, internal_providers={"vllm"})
    assert none.compare.versions is False


class TimedStore(FakeStore):
    """Jaeger 처럼 시작 시각으로 거른다."""

    async def search(self, service=None, start_us=None, end_us=None, min_duration_us=None, error_only=False, limit=100):
        out = await super().search(service, start_us, end_us, min_duration_us, error_only, limit=10_000)
        return [t for t in out if (start_us is None or t.start_us >= start_us)
                and (end_us is None or t.start_us < end_us)][:limit]


def test_api_compares_with_previous_period_of_same_length(tmp_path):
    prev = [_req(f"p{i}", 1000 + i, ai_s=1.0) for i in range(3)]
    cur = [_req(f"c{i}", 2000 + i, ai_s=4.0) for i in range(2)]
    store = TimedStore(prev + cur)
    with TestClient(create_app(store=store, web_dir=tmp_path / "none")) as c:
        m = c.get("/api/service-map", params={"from": us(1500), "to": us(2500)}).json()
        assert m["compare"] == {"versions": False, "prev": True}
        ai = next(n for n in m["nodes"] if n["name"] == "ai-server")
        assert ai["calls"] == 2 and ai["change"]["prev"] == {"calls": 3, "p90_ms": 1000.0, "error_ratio": 0.0}
        assert ai["change"]["version"] is None
        # 전체 기간은 직전 기간이 없어 읽지 않는다
        store.calls.clear()
        a = c.get("/api/service-map", params={"from": 1, "to": us(2500)}).json()
        assert a["compare"] == {"versions": False, "prev": False}
        assert all(n["change"] is None for n in a["nodes"]) and len(store.calls) == 1


def test_route_filter_by_card_does_not_mix_cards_with_same_route():
    # 웹 서버에도 「POST /chat」 입구가 있고, AI 서버도 「POST /chat」 처리 중에 사내 모델을 부른다
    spring_only = tr(sp("POST /chat", 0, 1, id="ws", service="demo-spring", kind="server",
                        attrs={"http.route": "/chat", "http.request.method": "POST"}), trace_id="w")
    m = build_service_map([_req("a", 10), spring_only], {}, internal_providers={"vllm"}, route="POST /chat")
    assert {n.name for n in m.nodes} >= {"demo-spring", "vllm"}
    only = build_service_map([_req("a", 10), spring_only], {}, internal_providers={"vllm"},
                             route="POST /chat", route_node="vllm")
    assert next(n for n in only.nodes if n.name == "demo-spring").calls == 1
    assert {n.name for n in only.nodes} == {"demo-spring", "ai-server", "vllm"}
    spring = build_service_map([_req("a", 10), spring_only], {}, internal_providers={"vllm"},
                               route="POST /chat", route_node="demo-spring")
    assert {n.name for n in spring.nodes} == {"demo-spring"}


def test_api_route_filter_passes_card(tmp_path):
    spring_only = tr(sp("POST /chat", 0, 1, id="ws", service="demo-spring", kind="server",
                        attrs={"http.route": "/chat", "http.request.method": "POST"}), trace_id="w")
    with TestClient(create_app(store=FakeStore([_req("a", 10), spring_only]), web_dir=tmp_path / "none")) as c:
        m = c.get("/api/service-map", params={"route": "POST /chat", "node": "demo-spring"}).json()
    assert {n["name"] for n in m["nodes"]} == {"demo-spring"}


def test_version_rollback_compares_the_last_switch():
    # a → b → a 로 되돌리면 마지막 바뀜(b → a)을 비교한다. 기간 시작부터를 「바뀐 뒤」로 묶지 않는다
    rs = [_req("a0", 0, "a", ai_s=1.0), _req("b0", 10, "b", ai_s=5.0), _req("b1", 20, "b", ai_s=5.0),
          _req("a1", 30, "a", ai_s=1.0)]
    v = next(n for n in build_service_map(rs, {}, internal_providers={"vllm"}).nodes if n.name == "ai-server").change.version
    assert (v.from_, v.to, v.at_us) == ("b", "a", us(30.5))
    assert (v.before.calls, v.after.calls) == (3, 1)
