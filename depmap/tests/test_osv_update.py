"""OSV 덤프 받기 — 127.0.0.1 에 띄운 가짜 저장소로 확인한다(외부 접속 없음)."""
import base64
import hashlib
import io
import json
import threading
import zipfile
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from depmap.osv_update import next_wait, read_meta, update


def zip_bytes(*ids, modified="2026-12-10T00:00:00Z"):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        for i in ids:
            z.writestr(f"{i}.json", json.dumps({
                "id": i, "modified": modified,
                "affected": [{"package": {"ecosystem": "PyPI", "name": "demo"},
                              "ranges": [{"type": "ECOSYSTEM", "events": [{"introduced": "0"}, {"fixed": "2"}]}]}]}))
    return buf.getvalue()


@pytest.fixture
def server():
    """body·etag·md5 를 바꿔 가며 응답하는 가짜 저장소. If-None-Match 가 같으면 304."""
    st = {"body": zip_bytes("GHSA-1"), "etag": '"v1"', "md5": None, "requests": []}

    class H(BaseHTTPRequestHandler):
        def do_GET(self):
            st["requests"].append(dict(self.headers))
            if self.headers.get("If-None-Match") == st["etag"]:
                self.send_response(304)
                self.end_headers()
                return
            md5 = st["md5"] or base64.b64encode(hashlib.md5(st["body"]).digest()).decode()
            self.send_response(200)
            self.send_header("ETag", st["etag"])
            self.send_header("x-goog-hash", "crc32c=AAAAAA==")      # GCS 는 두 줄로 나눠 보낸다
            self.send_header("x-goog-hash", f"md5={md5}")
            self.send_header("Content-Length", str(len(st["body"])))
            self.end_headers()
            self.wfile.write(st["body"])

        def log_message(self, *a):
            pass

    srv = ThreadingHTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    st["url"] = f"http://127.0.0.1:{srv.server_port}/PyPI/all.zip"
    yield st
    srv.shutdown()


def test_first_download_writes_zip_and_meta(tmp_path, server):
    dest = tmp_path / "all.zip"
    assert update(dest, server["url"]) == "updated"
    assert dest.read_bytes() == server["body"]
    assert dest.stat().st_mode & 0o777 == 0o644          # 임시 파일 권한(0600)을 물려받지 않는다
    meta = read_meta(dest)
    assert meta["etag"] == '"v1"' and meta["last_error"] is None and meta["fetched_at"]


def test_unchanged_etag_skips_download(tmp_path, server):
    dest = tmp_path / "all.zip"
    update(dest, server["url"])
    assert update(dest, server["url"]) == "unchanged"
    assert server["requests"][-1].get("If-None-Match") == '"v1"'
    assert dest.read_bytes() == server["body"]


def test_new_version_replaces_and_keeps_previous(tmp_path, server):
    dest = tmp_path / "all.zip"
    update(dest, server["url"])
    old = dest.read_bytes()
    server["body"], server["etag"] = zip_bytes("GHSA-1", "GHSA-2"), '"v2"'
    assert update(dest, server["url"]) == "updated"
    assert dest.read_bytes() == server["body"]
    assert dest.with_name("all.zip.prev").read_bytes() == old


@pytest.mark.parametrize("broken", ["md5", "not_zip", "empty"])
def test_bad_download_keeps_old_file_and_records_error(tmp_path, server, broken):
    dest = tmp_path / "all.zip"
    update(dest, server["url"])
    old = dest.read_bytes()
    server["etag"] = '"v2"'
    if broken == "md5":
        server["md5"] = base64.b64encode(b"0" * 16).decode()
    elif broken == "not_zip":
        server["body"] = b"<html>error</html>"
    else:
        server["body"] = zip_bytes()
    with pytest.raises(Exception):
        update(dest, server["url"])
    assert dest.read_bytes() == old
    assert read_meta(dest)["last_error"]
    assert {p.name for p in tmp_path.iterdir()} == {"all.zip", "all.zip.meta.json"}   # 임시 파일이 남지 않는다


def test_success_clears_previous_error(tmp_path, server):
    dest = tmp_path / "all.zip"
    update(dest, server["url"])
    server["etag"], server["body"] = '"v2"', b"broken"
    with pytest.raises(Exception):
        update(dest, server["url"])
    server["body"] = zip_bytes("GHSA-3")
    assert update(dest, server["url"]) == "updated"
    assert read_meta(dest)["last_error"] is None


def test_from_local_file_for_closed_network(tmp_path):
    src = tmp_path / "carried.zip"
    src.write_bytes(zip_bytes("GHSA-9"))
    dest = tmp_path / "data" / "all.zip"
    dest.parent.mkdir()
    assert update(dest, source=src) == "updated"
    assert dest.read_bytes() == src.read_bytes()
    assert read_meta(dest)["source"] == str(src)


def test_main_rejects_missing_source_without_touching_meta(tmp_path, monkeypatch):
    from depmap import app as app_module
    from depmap.osv_update import main
    monkeypatch.setattr(app_module, "OSV_ZIP", tmp_path / "all.zip")
    assert main(["--from", str(tmp_path / "no-such.zip")]) == 2
    assert read_meta(tmp_path / "all.zip") == {}


def test_from_local_file_rejects_broken_file(tmp_path):
    src = tmp_path / "carried.zip"
    src.write_bytes(b"not a zip")
    dest = tmp_path / "all.zip"
    with pytest.raises(Exception):
        update(dest, source=src)
    assert not dest.exists()


def test_next_wait():
    now = datetime(2026, 12, 11, 12, tzinfo=timezone.utc)
    assert next_wait(None, 24, now) == 0
    assert next_wait((now - timedelta(hours=30)).isoformat(), 24, now) == 0
    assert next_wait((now - timedelta(hours=20)).isoformat(), 24, now) == pytest.approx(4 * 3600)
