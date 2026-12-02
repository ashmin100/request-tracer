"""비밀 값 지우기: 키 이름에 비밀 단어가 든 값은 형식과 무관하게 [REDACTED]. 정상 긴 값은 남긴다."""

import json

import pytest
from fastapi.testclient import TestClient

from main import create_app
from tests.factory import sp, tr
from tests.test_api import FakeStore
from tracer.redact import is_secret_key, redact_obj, redact_text

KEYS = ["es_password", "file_server_token", "search_api_key", "api_key", "access_token", "google_client_secret",
        "google_refresh_token", "papago_api_key", "Authorization", "passwd", "aws_access_key", "x-apikey"]
SECRET = "S3cr3t-v4lue_xyz"


@pytest.mark.parametrize("key", KEYS)
@pytest.mark.parametrize("fmt", [
    '{{"{k}": "{v}", "other": 1}}',            # JSON
    '{{"{k}":"{v}"}}',                          # JSON 공백 없음
    "{{'{k}': '{v}', 'x': 'y'}}",               # 파이썬 dict 문자열
    "{k}={v}&next=1",                           # key=value
    '{k}="{v}"',                                # key="value"
    "{k}: {v}",                                 # 헤더 형식
    '{{\\"{k}\\": \\"{v}\\"}}',                 # JSON 안에 이스케이프된 JSON
])
def test_secret_values_redacted(key, fmt):
    out = redact_text(fmt.format(k=key, v=SECRET))
    assert SECRET not in out and "[REDACTED]" in out


def test_authorization_bearer_header():
    out = redact_text("Authorization: Bearer abc.def-ghi")
    assert "abc.def" not in out and out.startswith("Authorization: ")


@pytest.mark.parametrize("text", [
    '"es_password": null', '"es_password": ""', "es_password=", "'api_key': None",
])
def test_null_or_empty_left_alone(text):
    assert redact_text(text) == text


@pytest.mark.parametrize("text", [
    "req-7f3a9c 요청 시작", "trace 4bf92f3577b34da6a3ce929d0e0e4736", "context length 140213 > 131072",
    '{"gen_ai.usage.input_tokens": 1234, "max_tokens": 512}', "input_tokens=1000 output_tokens=20",
    "app.llm.tokens_per_sec=48.5", "tokenizer=qwen", "2026-12-02 10:41:01,217 INFO done", "a" * 64,
])
def test_normal_values_kept(text):
    assert redact_text(text) == text


def test_secret_key_names():
    assert all(is_secret_key(k) for k in KEYS)
    assert not any(is_secret_key(k) for k in ["input_tokens", "gen_ai.usage.output_tokens", "max_tokens",
                                              "tokenizer", "app.llm.tokens_per_sec", "token_count", "status"])


def test_redact_obj_walks_dicts_lists_and_secret_keys():
    obj = {"attrs": {"app.es_password": SECRET, "note": f'body {{"api_key": "{SECRET}"}}', "n": 3},
           "io": {"input": [{"content": f"password={SECRET}"}], "output": None}, "list": [f"token: {SECRET}"]}
    out = redact_obj(obj)
    assert SECRET not in json.dumps(out, ensure_ascii=False)
    assert out["attrs"]["n"] == 3 and out["io"]["output"] is None


def test_api_detail_errors_and_logs_redacted(tmp_path, monkeypatch):
    tid = "ab" * 16
    body = json.dumps({"es_password": SECRET, "file_server_token": SECRET, "query": "안녕"})
    t = tr(
        sp("POST /chat", 0, 5, id="r", kind="server", error=True, msg=f"login failed es_password={SECRET}",
           attrs={"app.request.id": "req-1", "http.request.body": body, "app.search_api_key": SECRET}),
        sp("agent.run", 0.1, 5, id="run", parent="r", attrs={"app.request.query": f"내 api_key: {SECRET} 맞나"}),
        trace_id=tid,
    )
    d = tmp_path / "log"
    d.mkdir()
    (d / "middleware.log").write_text(f"2026-12-02 10:41:01,000 INFO req-1 body={{'es_password': '{SECRET}'}} "
                                      f'"file_server_token":"{SECRET}"\n')
    monkeypatch.setenv("LOG_SOURCES", f"ai-server={d}")
    with TestClient(create_app(store=FakeStore([t]), web_dir=None)) as c:
        for path in [f"/api/traces/{tid}", "/api/errors", f"/api/traces/{tid}/logs?files=middleware.log",
                     "/api/traces", f"/api/traces/{tid}/causes"]:
            r = c.get(path)
            assert r.status_code == 200, path
            assert SECRET not in r.text, path
        assert "req-1" in c.get(f"/api/traces/{tid}").text


def test_true_false_values_are_never_masked():
    # "첫 토큰을 받았나" 같은 참·거짓 값은 키 이름에 token 이 있어도 비밀이 아니다
    from tracer.redact import redact_obj
    out = redact_obj({"app.llm.first_token_received": True, "app.auth.token": "abc123secret", "flag_token": False})
    assert out["app.llm.first_token_received"] is True and out["flag_token"] is False
    assert out["app.auth.token"] == "[REDACTED]"
