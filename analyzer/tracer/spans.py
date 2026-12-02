"""span 종류 판별과 속성 읽기. 속성은 전부 없을 수 있다고 보고 None 을 돌려준다."""

from __future__ import annotations

import ipaddress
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


# 화면·원인 문장에 쓰는 단계 한국어 이름. 모르는 이름은 원문(display_name) 그대로 둔다.
_STEP = {
    "chat.submit": "질문 보내기(브라우저)",
    "chat.authenticate": "로그인 확인",
    "chat.prepare": "계정·대화방·AI 모델 찾기",
    "chat.policy": "회사 보안 정책 읽기",
    "chat.history": "이전 대화 불러오기",
    "chat.build_request": "AI 서버에 보낼 요청 만들기",
    "chat.quota": "사용량 한도 확인",
    "chat.server_token": "AI 서버 접속 열쇠 붙이기",
    "chat.question_log": "질문 기록 남기기",
    "chat.relay_end": "답 받기 마무리",
    "chat.complete": "질문·답 저장",
    "chat.title": "대화 제목 만들기",
    "chat.quota_update": "사용량 다시 계산",
    "agent.prepare": "AI 작업 준비(도구·스킬 불러오기)",
    "agent.run": "AI가 답 만들기",
    "stream.hold": "답 내보내기 전 확인",
    "es.write": "검색 저장소에 기록",
    "es.search": "검색 저장소에서 찾기",
    "rerank": "검색 결과 순위 다시 매기기",
    "file.download": "파일 서버에서 내려받기",
    "file.fetch_text": "파일 서버에서 글자 가져오기",
    "file.upload": "파일 서버에 올리기",
    "content.precheck": "보내기 전 금지어·개인정보 검사",
    "docsbot.chat": "문서함 질문 답하기",
    "Transaction.commit": "데이터베이스 저장 확정",
}
# 요청 경로 → (받은 쪽 이름, 보낸 쪽 이름)
_ROUTE = {
    "/api/chat-agent/stream": ("웹 서버가 받은 채팅 질문", "웹 서버로 채팅 질문 보내기"),
    "/api/chat": ("웹 서버가 받은 채팅 질문", "웹 서버로 채팅 질문 보내기"),
    "/api/chat-title": ("웹 서버가 받은 대화 제목 요청", "웹 서버에 대화 제목 요청"),
    "/api/docsbot-chat": ("웹 서버가 받은 문서함 질문", "웹 서버로 문서함 질문 보내기"),
    "/api/chat/text-stream": ("AI 서버가 받은 질문", "AI 서버로 질문 넘기기"),
    "/api/chat/chattitle-generate": ("AI 서버가 받은 대화 제목 만들기 요청", "AI 서버에 대화 제목 만들기 요청"),
    "/api/chat/docsbot": ("AI 서버가 받은 문서함 질문", "AI 서버로 문서함 질문 넘기기"),
}
# 도구 이름: AI 서버 도구 docstring·deepagents 기본 도구 설명으로 뜻을 확인한 것만
_TOOL = {
    "load_file_content": "첨부 파일 내용 읽기",
    "load_files_list": "첨부 파일 목록 확인",
    "load_files": "첨부 파일 내려받기",
    "pandas_ai": "표 계산(스프레드시트)",
    "analyze_doc_table": "문서 속 표 분석",
    "report_artifact": "결과 파일 보고",
    "save_file": "파일 만들기·저장",
    "rag_search": "첨부 파일 안에서 찾기",
    "summary": "첨부 파일 요약",
    "web_search": "웹 검색",
    "docsbot_retrieve": "문서함 검색",
    "task": "보조 AI에게 일 맡기기",
    "ls": "폴더 목록 보기",
    "read_file": "파일 읽기",
    "write_file": "파일 쓰기",
    "glob": "파일 이름으로 찾기",
    "execute": "명령 실행",
    "write_todos": "할 일 목록 적기",
}
_SUBAGENT = {"skill-executor": "스킬 실행", "docsbot-agent": "문서함 질문"}
_TABLE = {
    "accounts": "계정", "chat_rooms": "대화방", "chat_messages": "대화 내용", "chat_files": "첨부 파일",
    "token_quotas": "사용량 한도", "usage_logs": "사용 기록", "system_preferences": "시스템 설정",
    "compliance_policies": "보안 정책", "ai_models": "AI 모델 목록", "servers": "서버 목록", "domains": "회사 정보",
}
_SQL_OP = {"SELECT": "조회", "INSERT": "저장", "UPDATE": "저장", "MERGE": "저장", "DELETE": "삭제", "CREATE": "준비"}
_SQL = re.compile(r"^(SELECT|INSERT|UPDATE|MERGE|DELETE|CREATE)\s+(?:TABLE\s+|INDEX\s+)?(\S+)")
_ORM = re.compile(r"^(?:(\w+)Repository\.\w+|Session\.\w+ (?:\S+\.)?(\w+))$")
_MODEL_PATHS = ("/chat/completions", "/v1/completions", "/v1/embeddings")


def _table_label(name: str) -> str:
    """demo.chat_rooms · ChatRoom · dev...data.ChatRoom → 대화방. 모르면 원문 마지막 조각."""
    last = name.rsplit(".", 1)[-1]
    snake = re.sub(r"(?<!^)(?=[A-Z])", "_", last).lower()
    return _TABLE.get(snake) or _TABLE.get(f"{snake}s") or _TABLE.get(re.sub(r"y$", "ies", snake)) or last


def tool_label(name: str) -> str:
    return _TOOL.get(name, name)


def _is_internal_host(host: str) -> bool:
    try:
        ip = ipaddress.ip_address(host)
    except ValueError:
        return "." not in host or host.endswith((".local", ".internal", ".svc", ".lan"))
    return ip.is_private or ip.is_loopback or ip.is_link_local


def call_target_label(s: Span) -> str:
    """나가는 호출의 대상을 사람이 읽을 이름으로. 사내 주소(IP·포트)는 드러내지 않는다."""
    url = text(s, "url.full") or text(s, "http.url") or ""
    try:
        u = urlsplit(url)
        host, path = u.hostname, u.path
    except ValueError:
        host, path = None, ""
    host = text(s, "server.address") or host
    if not host:
        return "다른 서버"
    what = "AI 모델 서버" if path.endswith(_MODEL_PATHS) else "서버"
    return f"사내 {what}" if _is_internal_host(host) else f"회사 밖 {what}({host})"


def step_label(s: Span) -> str:
    """단계(구간)의 한국어 이름. 웹 서버·AI 서버 단계와 확인된 도구만 바꾸고, 모르는 것은 원문."""
    n = s.name
    if n in _STEP:
        return _STEP[n]
    if is_llm(s):
        return "도구 안에서 AI 모델 호출" if text(s, "app.agent.layer") == "in_tool" else "AI 모델 호출"
    if is_tool(s):
        return f"도구: {tool_label(tool_name(s))}"
    if n.startswith("subagent "):
        sub = n.removeprefix("subagent ")
        return f"보조 AI({_SUBAGENT.get(sub, sub)})"
    if is_parse(s):
        return f"첨부 파일 읽기({n.removeprefix('parse ')})"
    if m := _SQL.match(n):
        return f"데이터베이스 {_SQL_OP[m.group(1)]}: {_table_label(m.group(2))}"
    if m := _ORM.match(n):
        return f"데이터베이스 작업: {_table_label(m.group(1) or m.group(2))}"
    shown = display_name(s)
    method, _, path = shown.partition(" ")
    if method in _HTTP_METHODS and path:
        if path in _ROUTE:
            return _ROUTE[path][1 if s.kind == "client" else 0]
        if s.kind == "client" and path.endswith(_MODEL_PATHS):
            return f"{call_target_label(s)} 호출"
    return shown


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
