import importlib.util
from pathlib import Path

_PATH = Path(__file__).resolve().parents[2] / "scripts" / "import_jaeger_backup.py"
_spec = importlib.util.spec_from_file_location("import_jaeger_backup", _PATH)
imp = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(imp)


def _rs(service, *ids):
    return {
        "resource": {"attributes": [{"key": "service.name", "value": {"stringValue": service}}]},
        "scopeSpans": [{"scope": {}, "spans": [{"traceId": t, "spanId": s, "name": "x"} for t, s in ids]}],
    }


def test_merge_drops_spans_seen_in_earlier_files():
    # 서비스별로 떠 둔 파일에는 같은 요청이 겹쳐 들어 있다. 같은 구간은 한 번만 보낸다.
    a = {"result": {"resourceSpans": [_rs("aichatter", ("t1", "s1"), ("t1", "s2"))]}}
    b = {"result": {"resourceSpans": [_rs("aichatter", ("t1", "s2")), _rs("demo-spring", ("t1", "s3"))]}}
    out = imp.merge_resource_spans([a, b])
    ids = [(s["traceId"], s["spanId"]) for rs in out for ss in rs["scopeSpans"] for s in ss["spans"]]
    assert ids == [("t1", "s1"), ("t1", "s2"), ("t1", "s3")]
    # 구간이 다 빠진 묶음은 보내지 않는다
    assert len(out) == 2
    assert out[1]["resource"]["attributes"][0]["value"]["stringValue"] == "demo-spring"


def test_merge_keeps_original_input_untouched():
    a = {"result": {"resourceSpans": [_rs("aichatter", ("t1", "s1"))]}}
    imp.merge_resource_spans([a, a])
    assert len(a["result"]["resourceSpans"][0]["scopeSpans"][0]["spans"]) == 1
