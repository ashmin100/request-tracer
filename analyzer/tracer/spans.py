"""span 종류 판별과 속성 읽기. 속성은 전부 없을 수 있다고 보고 None 을 돌려준다."""

from __future__ import annotations

import math
import re
from urllib.parse import urlsplit
from typing import Any

from tracer.model import Span, Trace


def num(span: Span, key: str) -> float | None:
    """숫자 속성. 없거나 숫자로 못 읽으면 None."""
    v: Any = span.attrs.get(key)
    if isinstance(v, bool) or v is None:
        return None
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    return f if math.isfinite(f) else None


def text(span: Span, key: str) -> str | None:
    v = span.attrs.get(key)
    return None if v is None else str(v)


def is_llm(s: Span) -> bool:
    return s.name.startswith("chat ")


def is_tool(s: Span) -> bool:
    return s.name.startswith("execute_tool ")


def is_parse(s: Span) -> bool:
    return s.name.startswith("parse ")


def _db_system(s: Span) -> str | None:
    """DB 종류. OTel 규약이 db.system 에서 db.system.name 으로 바뀌어 둘 다 본다."""
    v = s.attrs.get("db.system.name", s.attrs.get("db.system"))
    return str(v).lower() if v is not None else None


def is_es(s: Span) -> bool:
    """AI 서버가 직접 감싼 es.* 구간, 또는 Java agent 의 Elasticsearch 클라이언트 구간."""
    return s.name.startswith("es.") or _db_system(s) == "elasticsearch"


def is_db(s: Span) -> bool:
    return _db_system(s) is not None and not is_es(s)


def is_http_client(s: Span) -> bool:
    keys = ("http.request.method", "http.method", "url.full", "http.url", "server.address")
    return s.kind == "client" and any(k in s.attrs for k in keys)


_MODEL_API = re.compile(r"/(chat/)?completions$|/messages$|:(stream)?generateContent$")


def is_model_api(s: Span) -> bool:
    """모델 API 로 나간 HTTP 호출(OpenAI 호환·Anthropic·Gemini 경로). 모델 호출 구간과 같은 일이다."""
    return is_http_client(s) and bool(_MODEL_API.search(display_name(s)))


def is_asgi_internal(s: Span) -> bool:
    """FastAPI 자동 계측이 SSE 조각마다 만드는 내부 구간."""
    return s.name.endswith((" http send", " http receive"))


def http_failed(s: Span) -> bool:
    """오류 span 이거나 HTTP 상태가 4xx/5xx."""
    if s.error:
        return True
    code = num(s, "http.response.status_code")
    if code is None:
        code = num(s, "http.status_code")
    return code is not None and code >= 400


_ADDR_KEYS = ("server.address", "server.port", "url.full", "http.url")


def call_target(s: Span) -> str | None:
    """나가는 호출의 대상 호스트:포트. 대상 정보가 없으면 None."""
    host, port = text(s, "server.address"), text(s, "server.port")
    if host:
        return f"{host}:{port}" if port else host
    url = text(s, "url.full") or text(s, "http.url")
    if url:
        try:
            u = urlsplit(url)
            if u.hostname:
                p = u.port or {"http": 80, "https": 443}.get(u.scheme)
                return f"{u.hostname}:{p}" if p else u.hostname
        except ValueError:
            return None
    return None


_HTTP_METHODS = {"GET", "POST", "PUT", "PATCH", "DELETE", "HEAD", "OPTIONS"}
_ID_SEGMENT = re.compile(r"^(\d+|[0-9a-fA-F-]{16,})$")


def display_name(s: Span) -> str:
    """HTTP 클라이언트 구간은 이름이 메서드뿐(OTel 규약)이라 경로를 붙인다. 경로 속 숫자·긴 hex 는 {id} 로."""
    if s.name not in _HTTP_METHODS:
        return s.name
    url = text(s, "url.full") or text(s, "http.url")
    try:
        path = urlsplit(url).path if url else ""
    except ValueError:
        path = ""
    if not path:
        return s.name
    return f"{s.name} " + "/".join("{id}" if _ID_SEGMENT.match(seg) else seg for seg in path.split("/"))


def duration_key(s: Span) -> str:
    """평소 값 키. 나가는 호출은 같은 이름이라도 대상·경로마다 시간이 다르므로 둘 다 넣는다."""
    key = f"duration:{s.service}:{display_name(s)}"
    if s.kind == "client" or any(k in s.attrs for k in _ADDR_KEYS):
        target = call_target(s) if s.kind != "server" else None
        if target:
            key += f"@{target}"
    return key


_CANCEL_WORDS = ("CancelledError", "GeneratorExit")


def is_cancelled(t: Trace) -> bool:
    """사용자가 중단한 요청. 표시(app.request.cancelled·request.cancelled 이벤트) 또는
    예전 데이터처럼 CancelledError/GeneratorExit 로 오류가 된 span 이 있으면."""
    for s in t.spans:
        v = s.attrs.get("app.request.cancelled")
        if v is True or str(v).lower() == "true" or s.event("request.cancelled") is not None:
            return True
        if s.error:
            exc = s.event("exception")
            text = f"{s.error_message or ''} {exc.attrs.get('exception.type', '') if exc else ''}"
            if any(w in text for w in _CANCEL_WORDS):
                return True
    return False


def is_user_request(s: Span) -> bool:
    """들어온 요청(server 구간) 중 브라우저의 CORS 사전 확인(OPTIONS)은 빼고 센다."""
    return s.kind == "server" and text(s, "http.request.method") != "OPTIONS" and not s.name.startswith("OPTIONS ")


def is_user_trace(t: Trace) -> bool:
    """사용자가 보낸 요청이 있는 추적. 서버 기동 때 DB 만들기, 페이지 로드, OPTIONS 만 있는 추적은 아니다."""
    return t.in_progress or t.incomplete or any(is_user_request(s) for s in t.spans)


def route_of(t: Trace) -> str | None:
    """요청 경로: 가장 먼저 시작한 SERVER span 의 method + http.route. 없으면 그 span(없으면 루트) 이름."""
    servers = [s for s in t.spans if s.kind == "server"]
    root = min(servers, key=lambda s: (s.start_us, -s.duration_us)) if servers else t.root()
    if root is None:
        return None
    route = text(root, "http.route")
    method = text(root, "http.request.method") or text(root, "http.method")
    if route:
        return f"{method} {route}" if method else route
    return root.name


def tool_name(s: Span) -> str:
    return text(s, "gen_ai.tool.name") or s.name.removeprefix("execute_tool ")


def model_of(s: Span) -> str:
    return text(s, "gen_ai.request.model") or s.name.removeprefix("chat ")


def ancestors(trace: Trace, s: Span) -> list[Span]:
    out, seen = [], {s.span_id}
    cur = trace.span(s.parent_id)
    while cur is not None and cur.span_id not in seen:
        out.append(cur)
        seen.add(cur.span_id)
        cur = trace.span(cur.parent_id)
    return out


def layer(trace: Trace, s: Span) -> str:
    """main | in_tool. 속성이 없으면 조상에 도구가 있는지로 판단."""
    v = text(s, "app.agent.layer")
    if v in ("main", "in_tool"):
        return v
    return "in_tool" if any(is_tool(a) for a in ancestors(trace, s)) else "main"


def ttft_ms(s: Span) -> float | None:
    ev = s.event("first_token")
    if ev is not None:
        return (ev.ts_us - s.start_us) / 1000
    return num(s, "app.llm.ttft_ms")


def gen_tps(s: Span) -> float | None:
    """출력 토큰 ÷ (끝 − 첫 토큰). 첫 토큰이 없으면 app.llm.tokens_per_sec."""
    out = num(s, "gen_ai.usage.output_tokens")
    ttft = ttft_ms(s)
    if out is not None and out > 0 and ttft is not None:
        gen_s = s.duration_us / 1e6 - ttft / 1000
        if gen_s > 0:
            return out / gen_s
    return num(s, "app.llm.tokens_per_sec")


def is_failed_tool(s: Span) -> bool:
    return s.error or text(s, "app.tool.status") == "error" or s.event("tool.error_swallowed") is not None


def fmt_dur(seconds: float) -> str:
    """원인 문구의 시간 표기: 1초 미만 "3.9ms", 1초 이상 "1.23초", 60초 이상 "2분 32초"."""
    if seconds < 1 and round(seconds * 1000, 1) < 1000:
        return f"{seconds * 1000:.1f}ms"
    if round(seconds, 2) < 60:
        return f"{seconds:.2f}초"
    m, sec = divmod(int(round(seconds)), 60)
    return f"{m}분 {sec}초"


def fmt_chars(n: float) -> str:
    if n >= 10_000:
        return f"{n / 10_000:.0f}만 자"
    return f"{n:,.0f}자"


def median(xs: list[float]) -> float:
    s = sorted(xs)
    n = len(s)
    mid = n // 2
    return s[mid] if n % 2 else (s[mid - 1] + s[mid]) / 2


def percentile(xs: list[float], p: float) -> float:
    s = sorted(xs)
    k = (len(s) - 1) * p
    lo, hi = math.floor(k), math.ceil(k)
    return s[lo] + (s[hi] - s[lo]) * (k - lo)
