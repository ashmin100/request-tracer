"""/api/status 의 오래된 자료·받기 실패 표시와 자동 받기. 대상 저장소 없이 가짜 덤프로 확인한다."""
import json
import time
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

from depmap import app as app_module
from tests.test_osv_update import zip_bytes


@pytest.fixture
def make_client(tmp_path, monkeypatch):
    def make(modified, meta=None, env=None):
        z = tmp_path / "all.zip"
        z.write_bytes(zip_bytes("GHSA-1", modified=modified))
        if meta is not None:
            (tmp_path / "all.zip.meta.json").write_text(json.dumps(meta))
        monkeypatch.setattr(app_module, "OSV_ZIP", z)
        monkeypatch.setattr(app_module, "load_projects", lambda: [])
        for k, v in (env or {}).items():
            monkeypatch.setenv(k, v)
        return TestClient(app_module.create_app())
    return make


def ago(days):
    return (datetime.now(timezone.utc) - timedelta(days=days)).strftime("%Y-%m-%dT%H:%M:%SZ")


def test_fresh_data_is_not_stale(make_client):
    with make_client(ago(2)) as c:
        osv = c.get("/api/status").json()["osv"]
    assert osv["latest"] == ago(2)[:10] and osv["age_days"] == 2
    assert osv["stale"] is False and osv["stale_days"] == 7 and osv["last_error"] is None


def test_old_data_is_stale(make_client):
    with make_client(ago(9)) as c:
        osv = c.get("/api/status").json()["osv"]
    assert osv["stale"] is True and osv["age_days"] == 9


def test_stale_days_from_env(make_client):
    with make_client(ago(4), env={"DEPMAP_OSV_STALE_DAYS": "3"}) as c:
        assert c.get("/api/status").json()["osv"]["stale"] is True


def test_last_error_is_shown(make_client):
    meta = {"checked_at": "2026-12-11T00:00:00+00:00", "last_error": "URLError: 연결 거부"}
    with make_client(ago(1), meta) as c:
        osv = c.get("/api/status").json()["osv"]
    assert osv["last_error"] == "URLError: 연결 거부" and osv["checked_at"] == meta["checked_at"]


def test_auto_update_off_by_default(make_client, monkeypatch):
    calls = []
    monkeypatch.setattr(app_module, "update", lambda *a, **k: calls.append(1) or "unchanged")
    with make_client(ago(1)) as c:
        c.get("/api/status")
        time.sleep(0.2)
    assert calls == []


def test_auto_update_runs_and_rereads(make_client, monkeypatch):
    def fake_update(dest, *a, **k):
        dest.write_bytes(zip_bytes("GHSA-1", "GHSA-2", modified=ago(0)))
        return "updated"
    monkeypatch.setattr(app_module, "update", fake_update)
    with make_client(ago(9), env={"DEPMAP_OSV_AUTO_HOURS": "24"}) as c:
        for _ in range(50):
            if c.get("/api/status").json()["osv"]["age_days"] == 0:
                break
            time.sleep(0.1)
        assert c.get("/api/status").json()["osv"]["stale"] is False
