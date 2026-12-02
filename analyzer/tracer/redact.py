"""비밀 값 지우기. 화면으로 나가는 모든 문자열(로그 줄, span 속성, 오류 메시지, 입력·출력)에 같은 규칙을 쓴다.

Collector 가 저장 전에 한 번 지우지만, 그 전에 쌓인 데이터와 로그 파일은 거치지 않으므로 여기서 다시 지운다.
1. 키 이름에 비밀 단어(password·secret·token·api_key·authorization 등)가 든 값: JSON·파이썬 dict·key=value·헤더 형식
2. 모양으로 알 수 있는 값: 이메일·휴대전화·주민등록번호·JWT·Bearer·API 키 모양
값이 null 이거나 빈 문자열이면 그대로 둔다.
"""

from __future__ import annotations

import re
from typing import Any

MASK = "[REDACTED]"
_SECRET_WORDS = ("password", "passwd", "secret", "token", "api_key", "apikey", "access_key", "refresh_token",
                 "client_secret", "authorization")
# 토큰 "개수" 같은 이름은 비밀이 아니다
_NOT_SECRET = ("tokens", "token_count", "tokenizer", "token_usage")

_K = r"[A-Za-z0-9_.\-]+"
_KEYED = [
    re.compile(rf'\\"({_K})\\"(\s*:\s*)\\"((?:(?!\\").)+?)\\"'),             # JSON 안에 이스케이프된 JSON
    re.compile(rf'"({_K})"(\s*:\s*)"((?:[^"\\]|\\.)+)"'),                     # JSON 문자열 값
    re.compile(rf'"({_K})"(\s*:\s*)(-?\d[\w.\-]*)'),                          # JSON 숫자 값
    re.compile(rf"'({_K})'(\s*:\s*)'((?:[^'\\]|\\.)+)'"),                     # 파이썬 dict 문자열
    re.compile(rf"(?<![\w.\-])({_K})(\s*=\s*)\"([^\"]+)\""),                  # key="value"
    re.compile(rf"(?<![\w.\-])({_K})(\s*=\s*)'([^']+)'"),                     # key='value'
    re.compile(rf"(?<![\w.\-])({_K})(\s*=\s*)(?![\"'\s])([^\s,;&'\"]+)"),     # key=value
    re.compile(rf"(?<![\w.\-\"'])({_K})(:[ \t]*)(?![\"'\s{{\[])((?:(?:Bearer|Basic|Token)\s+)?[^\s,;}}\]]+)"),  # 헤더
]
_SHAPES = [
    re.compile(r"[\w.!#$%&'*+/=?^`{|}~-]+@[\w-]+(?:\.[\w-]+)+"),  # 이메일
    re.compile(r"(?:\+82[ .-]?|\b0)1[016789][ .-]?\d{3,4}[ .-]?\d{4}\b"),  # 휴대전화
    re.compile(r"\b\d{2}(?:0[1-9]|1[0-2])(?:0[1-9]|[12]\d|3[01])-[1-4]\d{6}\b"),  # 주민등록번호
    re.compile(r"\beyJ[\w-]+\.[\w-]+\.[\w-]+"),  # JWT
    re.compile(r"(?i)\bbearer\s+[\w.~+/=-]{8,}"),
    re.compile(r"(?i)\b(?:sk|pk|rk|tvly|ghp|gho|ghs|glpat|xox[abpr])[-_][A-Za-z0-9_-]{16,}"
               r"|\bAKIA[0-9A-Z]{16}\b|\bAIza[0-9A-Za-z_-]{35}"),  # API 키 모양
]


def is_secret_key(key: str) -> bool:
    k = key.lower().replace("-", "_")
    if any(x in k for x in _NOT_SECRET):
        return False
    return any(w in k for w in _SECRET_WORDS)


def _mask(m: re.Match[str]) -> str:
    key, sep = m.group(1), m.group(2)
    if not is_secret_key(key):
        return m.group(0)
    whole, value = m.group(0), m.group(m.lastindex or 3)
    # 값 부분만 바꾸고 따옴표 등 앞뒤 모양은 남긴다
    start = m.start(m.lastindex or 3) - m.start(0)
    end = m.end(m.lastindex or 3) - m.start(0)
    return whole[:start] + MASK + whole[end:] if value and value != MASK else whole


def redact_text(text: str) -> str:
    for p in _KEYED:
        text = p.sub(_mask, text)
    for p in _SHAPES:
        text = p.sub(MASK, text)
    return text


def redact_obj(obj: Any) -> Any:
    """dict·list 안의 문자열을 모두 지운다. 비밀 이름 키의 값은 통째로 가린다."""
    if isinstance(obj, str):
        return redact_text(obj)
    if isinstance(obj, list):
        return [redact_obj(v) for v in obj]
    if isinstance(obj, dict):
        return {k: (MASK if isinstance(k, str) and is_secret_key(k) and v not in (None, "") and not isinstance(v, (dict, list, bool))
                    else redact_obj(v)) for k, v in obj.items()}
    return obj
