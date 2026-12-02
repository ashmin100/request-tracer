from tests.factory import sp, tr
from tracer.rules import Cause
from tracer.service_map import build_service_map


def one(tid, slow_llm=False):
    return tr(
        sp("documentLoad", 0, 10, id=f"{tid}f", service="demo-front", kind="client"),
        sp("POST /api/chat", 0.1, 9.9, id=f"{tid}s", parent=f"{tid}f", service="demo-spring", kind="server"),
        sp("POST", 0.2, 9.8, id=f"{tid}sc", parent=f"{tid}s", service="demo-spring", kind="client"),
        sp("POST /chat", 0.3, 9.7, id=f"{tid}a", parent=f"{tid}sc", service="ai-server", kind="server"),
        sp("chat qwen", 1, 5 if slow_llm else 3, id=f"{tid}l", parent=f"{tid}a", kind="client",
           attrs={"gen_ai.provider.name": "vllm"}),
        sp("es.write", 6, 6.5, id=f"{tid}e", parent=f"{tid}a", kind="client", error=True, msg="timeout"),
        sp("file.download", 5, 5.5, id=f"{tid}d", parent=f"{tid}a", kind="client"),
        trace_id=tid,
    )


def test_nodes_and_edges_cross_service_and_virtual_targets():
    causes = {"a": [Cause(span_id="al", rule_id="R1", severity="high", message="m", evidence={})]}
    m = build_service_map([one("a", slow_llm=True), one("b")], causes, internal_providers={"vllm"})
    nodes = {n.name: n for n in m.nodes}
    assert set(nodes) == {"demo-front", "demo-spring", "ai-server", "vllm", "elasticsearch", "file-server"}
    edges = {(e.source, e.target): e for e in m.edges}
    assert edges[("demo-front", "demo-spring")].calls == 2
    assert edges[("demo-spring", "ai-server")].avg_ms == 9400.0
    assert edges[("ai-server", "vllm")].avg_ms == 3000.0
    assert ("ai-server", "elasticsearch") in edges and ("ai-server", "file-server") in edges
    assert nodes["vllm"].cause_ratio == 0.5 and nodes["vllm"].kind == "llm"
    assert nodes["elasticsearch"].error_ratio == 1.0
    assert nodes["demo-spring"].cause_ratio == 0.0


def test_empty():
    m = build_service_map([], {}, internal_providers=set())
    assert m.nodes == [] and m.edges == []
