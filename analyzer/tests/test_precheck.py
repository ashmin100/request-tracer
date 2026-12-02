"""금지어·개인정보 사전 검사(content.precheck) 결과 보기."""

from fastapi.testclient import TestClient

from main import create_app
from tests.factory import sp, tr
from tests.test_api import FakeStore
from tracer.api import kind_group
from tracer.errors import group_errors
from tracer.precheck import precheck_of, summarize

BLK = "b" * 32
HIT = "a" * 32
CLEAN = "f" * 32


def check(id, source, blocked, words=(), pii=None, chars=120, error=False, parent="r", **extra):
    attrs = {"app.precheck.blocked": blocked, "app.precheck.block_words": list(words),
             "app.precheck.block_word_count": len(words), "app.precheck.source": source,
             "app.precheck.text_chars": chars}
    if pii:
        attrs["app.precheck.pii_total"] = sum(pii.values())
        attrs.update({f"app.precheck.pii.{k}": v for k, v in pii.items()})
    attrs.update(extra)
    return sp("content.precheck", 0.1, 0.2, id=id, parent=parent, attrs=attrs, error=error,
              msg="blocked by policy" if error else None)


def blocked_trace():
    return tr(
        sp("POST /chat", 0, 1, id="r", kind="server", error=True, msg="403 금지어"),
        check("pc1", "message", True, words=["비밀", "기밀"], pii={"phone": 1, "email": 2}, error=True),
        trace_id=BLK,
    )


def hit_trace():
    return tr(
        sp("POST /chat", 0, 3, id="r2", kind="server"),
        check("pc2", "message", False, pii={"email": 1}, parent="r2"),
        check("pc3", "attachment", False, parent="r2"),
        trace_id=HIT,
    )


def clean_trace():
    return tr(sp("POST /chat", 0, 2, id="r3", kind="server"), trace_id=CLEAN)


def test_kind_group():
    assert kind_group(sp("content.precheck", 0, 1)) == "precheck"


def test_precheck_of_reads_attrs_and_tolerates_missing():
    p = precheck_of(blocked_trace().spans[1])
    assert p.model_dump() == {"span_id": "pc1", "source": "message", "blocked": True,
                              "block_words": ["비밀", "기밀"], "block_word_count": 2,
                              "pii": {"email": 2, "phone": 1}, "pii_total": 3, "text_chars": 120}
    bare = precheck_of(sp("content.precheck", 0, 1, id="x"))
    assert (bare.blocked, bare.block_words, bare.block_word_count, bare.pii, bare.pii_total) == (False, [], 0, {}, 0)
    # 개수 속성이 없으면 목록 길이, 합계가 없으면 타입별 합
    p = precheck_of(sp("content.precheck", 0, 1, attrs={"app.precheck.block_words": ["a"],
                                                        "app.precheck.pii.phone": 2}))
    assert (p.block_word_count, p.pii_total) == (1, 2)


def test_summary_counts_per_check_only():
    s = summarize([blocked_trace(), hit_trace(), clean_trace()])
    assert (s.checks, s.blocked, s.with_hits) == (3, 1, 2)
    assert [(w.word, w.count) for w in s.block_words] == [("기밀", 1), ("비밀", 1)]
    assert [(p.type, p.count) for p in s.pii] == [("email", 3), ("phone", 1)]
    assert [(b.source, b.checks, b.blocked) for b in s.by_source] == [("message", 2, 1), ("attachment", 1, 0)]


def test_blocked_check_is_not_an_error_group_but_noted_in_analysis():
    groups = group_errors([blocked_trace()], {})
    assert [g.span_name for g in groups] == ["POST /chat"]  # 차단한 검사 span 자체는 묶지 않는다
    assert "사전 검사에서 차단됨(금지어 2개, 개인정보 3건)" in groups[0].analysis


def test_api_detail_list_and_summary():
    with TestClient(create_app(store=FakeStore([blocked_trace(), hit_trace(), clean_trace()]), web_dir=None)) as c:
        rows = {r["trace_id"]: r for r in c.get("/api/traces").json()}
        assert (rows[BLK]["precheck_blocked"], rows[BLK]["precheck_hits"]) == (True, 5)
        assert (rows[HIT]["precheck_blocked"], rows[HIT]["precheck_hits"]) == (False, 1)
        assert (rows[CLEAN]["precheck_blocked"], rows[CLEAN]["precheck_hits"]) == (False, 0)
        d = c.get(f"/api/traces/{HIT}").json()
        assert [p["span_id"] for p in d["prechecks"]] == ["pc2", "pc3"]
        assert c.get(f"/api/traces/{CLEAN}").json()["prechecks"] == []
        s = c.get("/api/security/precheck", params={"from": 1, "to": 2}).json()
        assert s["checks"] == 3 and s["blocked"] == 1 and s["with_hits"] == 2
        assert set(s) == {"checks", "blocked", "with_hits", "block_words", "pii", "by_source"}
