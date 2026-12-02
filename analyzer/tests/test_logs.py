"""요청 로그 붙여 보기: 있는 로그 파일을 그때그때 읽어 요청 번호가 든 줄만 찾는다."""

from datetime import datetime

import pytest
from fastapi.testclient import TestClient

from main import create_app
from tests.factory import sp, tr
from tests.test_api import FakeStore
from tracer.logs import parse_line, redact_line

TID = "ab" * 16
REQ = "req-7f3a9c"


def trace_at(start: datetime, request_id: str | None = REQ):
    attrs = {"app.request.id": request_id} if request_id else {}
    t = tr(sp("POST /chat", 0, 2, id="r", kind="server", service="ai-server", attrs=attrs), trace_id=TID)
    shift = int(start.timestamp() * 1e6) - t.start_us
    return t.model_copy(update={"spans": [s.model_copy(update={"start_us": s.start_us + shift}) for s in t.spans]})


@pytest.fixture
def logdir(tmp_path, monkeypatch):
    d = tmp_path / "svc-log"
    (d / "archive" / "2026-12-01").mkdir(parents=True)
    (d / "archive" / "2026-11-20").mkdir(parents=True)
    (d / "info.log").write_text(
        f"2026-12-02 10:41:01,217 INFO [{REQ}] 요청 시작\n"
        "2026-12-02 10:41:01,300 INFO [req-other] 다른 요청\n"
        f"\x1b[31m2026-12-02 10:41:03,000 ERROR [{REQ}] 실패 user=kim@example.com key=sk-abcdefghijklmnop1234\x1b[0m\n"
    )
    (d / "warning.log").write_text(f"2026-12-02 10:41:02.5 WARNING {REQ} 느림 password=hunter2\n")
    (d / "middleware.log").write_text(f"{REQ} 미들웨어 줄(시각 없음)\n")
    (d / "archive" / "2026-12-01" / "info.log").write_text(f"2026-12-01 23:59:59,000 INFO {REQ} 어제 넘어온 줄\n")
    (d / "archive" / "2026-11-20" / "info.log").write_text(f"2026-11-20 00:00:00,000 INFO {REQ} 오래된 줄\n")
    monkeypatch.setenv("LOG_SOURCES", f"ai-server={d}")
    monkeypatch.delenv("LOG_FILES_ALLOWED", raising=False)
    monkeypatch.delenv("LOG_FILES_DEFAULT", raising=False)
    return d


def client(traces):
    return TestClient(create_app(store=FakeStore(traces), web_dir=None))


def test_sources(logdir):
    with client([]) as c:
        body = c.get("/api/logs/sources").json()
    assert body == {"enabled": True, "services": [{
        "service": "ai-server", "files_allowed": ["info.log", "warning.log", "middleware.log"],
        "files_default": ["info.log", "warning.log"], "archive_available": True}]}


def test_sources_disabled_without_env(monkeypatch):
    monkeypatch.delenv("LOG_SOURCES", raising=False)
    with client([]) as c:
        assert c.get("/api/logs/sources").json() == {"enabled": False, "services": []}
        r = c.get(f"/api/traces/{TID}/logs").json()
        assert r["enabled"] is False and r["lines"] == []


def test_trace_logs_default_files_time_order_redacted(logdir):
    with client([trace_at(datetime(2026, 12, 2, 10, 41, 0))]) as c:
        r = c.get(f"/api/traces/{TID}/logs").json()
    assert r["enabled"] is True and r["request_ids"] == [REQ] and r["truncated"] is False
    texts = [x["text"] for x in r["lines"]]
    assert len(texts) == 3 and "다른 요청" not in " ".join(texts)
    assert [x["file"] for x in r["lines"]] == ["info.log", "warning.log", "info.log"]  # 시간순
    assert [x["level"] for x in r["lines"]] == ["INFO", "WARNING", "ERROR"]
    err = texts[2]
    assert "\x1b" not in err and "kim@example.com" not in err and "sk-abcdef" not in err
    assert err.count("[REDACTED]") == 2
    assert "hunter2" not in texts[1]
    assert r["lines"][0]["ts_us"] == int(datetime(2026, 12, 2, 10, 41, 1, 217000).timestamp() * 1e6)
    assert r["searched_files"] == ["ai-server:info.log", "ai-server:warning.log"]


def test_archive_only_near_dates(logdir):
    with client([trace_at(datetime(2026, 12, 2, 0, 0, 5))]) as c:
        r = c.get(f"/api/traces/{TID}/logs", params={"files": "info.log", "archive": 1}).json()
    texts = " ".join(x["text"] for x in r["lines"])
    assert "어제 넘어온 줄" in texts and "오래된 줄" not in texts
    assert "ai-server:archive/2026-12-01/info.log" in r["searched_files"]


def test_line_without_timestamp_has_null_ts(logdir):
    with client([trace_at(datetime(2026, 12, 2, 10, 41, 0))]) as c:
        r = c.get(f"/api/traces/{TID}/logs", params={"files": "middleware.log"}).json()
    [line] = r["lines"]
    assert line["ts_us"] is None and line["level"] is None


def test_bad_file_names_are_422(logdir):
    with client([trace_at(datetime(2026, 12, 2, 10, 41, 0))]) as c:
        for files in ["error.log", "../info.log", "archive/info.log", "info.log,..", "request.log"]:
            assert c.get(f"/api/traces/{TID}/logs", params={"files": files}).status_code == 422, files


def test_trace_without_request_id(logdir):
    with client([trace_at(datetime(2026, 12, 2, 10, 41, 0), request_id=None)]) as c:
        r = c.get(f"/api/traces/{TID}/logs").json()
    assert r["request_ids"] == [] and r["lines"] == []


def test_line_cap_and_length_cap(logdir):
    long_line = f"2026-12-02 10:41:01,000 INFO {REQ} " + "가" * 900
    (logdir / "info.log").write_text("\n".join([long_line] * 700) + "\n")
    with client([trace_at(datetime(2026, 12, 2, 10, 41, 0))]) as c:
        r = c.get(f"/api/traces/{TID}/logs", params={"files": "info.log"}).json()
    assert len(r["lines"]) == 500 and r["truncated"] is True
    assert all(len(x["text"]) <= 500 for x in r["lines"])


def test_byte_cap_reads_from_the_end(logdir, monkeypatch):
    # 끝에서부터 읽으므로 상한에 닿아도 가장 최근 줄은 찾는다
    last = (logdir / "info.log").read_bytes().splitlines(keepends=True)[-1]
    monkeypatch.setattr("tracer.logs.MAX_BYTES_PER_FILE", len(last) + 1)
    with client([trace_at(datetime(2026, 12, 2, 10, 41, 0))]) as c:
        r = c.get(f"/api/traces/{TID}/logs", params={"files": "info.log"}).json()
    assert r["truncated"] is True
    assert [x["level"] for x in r["lines"]] == ["ERROR"]


def test_big_file_recent_line_found(logdir, monkeypatch):
    monkeypatch.setattr("tracer.logs.MAX_BYTES_PER_FILE", 256 * 1024)
    monkeypatch.setattr("tracer.logs.BLOCK_BYTES", 4096)
    filler = "2026-12-02 10:40:59,000 INFO [req-other] " + "x" * 80 + "\n"
    with (logdir / "info.log").open("w") as fh:
        fh.write(f"2026-12-02 10:40:59,000 INFO {REQ} 맨 앞의 줄\n")
        fh.write(filler * 20000)  # 약 2.4MB
        fh.write(f"2026-12-02 10:41:05,000 INFO {REQ} 맨 끝의 줄\n")
    with client([trace_at(datetime(2026, 12, 2, 10, 41, 0))]) as c:
        r = c.get(f"/api/traces/{TID}/logs", params={"files": "info.log"}).json()
    assert [x["text"][-6:] for x in r["lines"]] == ["맨 끝의 줄"] and r["truncated"] is True


def test_stops_before_trace_start_minus_5min(logdir):
    with (logdir / "info.log").open("w") as fh:
        fh.write(f"2026-12-02 09:00:00,000 INFO {REQ} 한 시간 전 같은 번호\n")
        fh.write("2026-12-02 10:30:00,000 INFO [req-other] 11분 전\n")
        fh.write(f"2026-12-02 10:41:01,000 INFO {REQ} 지금\n")
    with client([trace_at(datetime(2026, 12, 2, 10, 41, 0))]) as c:
        r = c.get(f"/api/traces/{TID}/logs", params={"files": "info.log"}).json()
    assert [x["text"][-2:] for x in r["lines"]] == ["지금"] and r["truncated"] is False


def test_lines_still_in_time_order_and_partial_utf8_safe(logdir, monkeypatch):
    monkeypatch.setattr("tracer.logs.BLOCK_BYTES", 7)  # 블록 경계가 한글 중간에 걸리게
    with client([trace_at(datetime(2026, 12, 2, 10, 41, 0))]) as c:
        r = c.get(f"/api/traces/{TID}/logs").json()
    assert [x["file"] for x in r["lines"]] == ["info.log", "warning.log", "info.log"]
    assert "요청 시작" in r["lines"][0]["text"]


@pytest.mark.parametrize("line, ts, level", [
    ("2026-12-02 10:41:01,217 INFO x", datetime(2026, 12, 2, 10, 41, 1, 217000), "INFO"),
    ("[2026-12-02 10:41:01] [warning] x", datetime(2026, 12, 2, 10, 41, 1), "WARNING"),
    ("2026-12-02T10:41:01.5Z ERROR x", None, "ERROR"),
    ("그냥 줄", None, None),
])
def test_parse_line(line, ts, level):
    got_ts, got_level = parse_line(line)
    assert got_level == level
    if ts is not None:
        assert got_ts == int(ts.timestamp() * 1e6)
    elif "Z" in line:
        assert got_ts == 1796208061500000  # UTC 표기는 그대로 UTC
    else:
        assert got_ts is None


def test_redact_line_patterns():
    s = redact_line('tel 010-1234-5678 rrn 900101-1234567 jwt eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiIxIn0.c2ln '
                    'Authorization: Bearer abcdefghijklmnopqrstu {"password": "p@ss w"} token=xyz')
    for secret in ["010-1234-5678", "900101-1234567", "eyJhbGci", "abcdefghijklmnopqrstu", "p@ss w", "xyz"]:
        assert secret not in s, secret
    assert "req-7f3a9c" in redact_line("req-7f3a9c " + "a" * 32)  # 요청 번호·긴 id 는 지우지 않는다


def test_truncation_never_splits_redaction_mark():
    from tracer.logs import cut

    text = "x" * 495 + "[REDACTED] 뒤"
    assert cut(text, 500) == "x" * 495
    assert cut("y" * 490 + "[REDACTED]" + "z" * 20, 500) == "y" * 490 + "[REDACTED]"
    assert cut("짧은 줄", 500) == "짧은 줄"
