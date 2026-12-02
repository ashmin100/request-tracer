"""span 에 싣는 글자를 다루는 규칙.

기본은 원문을 싣지 않고 길이·종류만 남긴다. TRACE_CONTENT_ENABLED=true 일 때만 입력·출력 원문을
싣는데, 큰 값을 통째로 직렬화하지 않도록 길이 상한(TRACE_CONTENT_MAX_CHARS)을 먼저 적용한 뒤
JSON 으로 만든다. 이미지는 "[image]" 표시만 남기고 base64 는 싣지 않는다.
"""

from __future__ import annotations

import json
import os
import re
from typing import Any

ERROR_MAX_CHARS = 500
CONTENT_MAX_CHARS_DEFAULT = 20000
IMAGE_MARK = "[image]"

_DATA_URI = re.compile(r"data:[\w/+.-]+;base64,[A-Za-z0-9+/=]*")
_ROLES = {"human": "user", "ai": "assistant", "system": "system", "tool": "tool",
          "AIMessageChunk": "assistant"}
_IMAGE_PART_TYPES = ("image_url", "image", "input_image")


def content_enabled() -> bool:
    return os.getenv("TRACE_CONTENT_ENABLED", "").strip().lower() == "true"


def content_max_chars() -> int:
    try:
        return max(int(os.getenv("TRACE_CONTENT_MAX_CHARS", CONTENT_MAX_CHARS_DEFAULT)), 0)
    except ValueError:
        return CONTENT_MAX_CHARS_DEFAULT


def error_text(error: BaseException) -> str:
    detail = str(error).strip()
    if len(detail) > ERROR_MAX_CHARS:
        detail = detail[:ERROR_MAX_CHARS] + "..."
    return f"{type(error).__name__}: {detail}" if detail else type(error).__name__


def char_len(value: Any) -> int:
    """메시지·도구 결과의 글자 수. 이미지 같은 큰 비텍스트 조각을 직렬화하지 않는다."""
    if value is None:
        return 0
    content = getattr(value, "content", value)
    if isinstance(content, str):
        return len(content)
    if isinstance(content, list):
        return sum(len(p) if isinstance(p, str) else len(p.get("text") or "") if isinstance(p, dict) else 0
                   for p in content)
    if isinstance(content, dict):
        return sum(char_len(v) for v in content.values())
    return len(str(content)) if isinstance(content, (int, float, bool)) else 0


class _Budget:
    """한 속성(필드)에 실을 글자 예산. 넘는 부분은 자르고 "…(N자 생략)" 을 붙인다."""

    def __init__(self, limit: int):
        self.left = limit

    def take(self, text: str) -> str:
        text = _DATA_URI.sub(IMAGE_MARK, text[: self.left + 64]) if "base64," in text[: self.left + 64] else text
        if len(text) <= self.left:
            self.left -= len(text)
            return text
        kept, self.left = max(self.left, 0), 0
        return f"{text[:kept]}…({len(text) - kept}자 생략)"

    def bound(self, value: Any) -> Any:
        """dict/list/str 를 예산 안으로 줄인다(직렬화 전에)."""
        if isinstance(value, str):
            return self.take(value)
        if isinstance(value, dict):
            return {str(k): self.bound(v) for k, v in value.items()}
        if isinstance(value, (list, tuple)):
            return [self.bound(v) for v in value]
        if value is None or isinstance(value, (int, float, bool)):
            return value
        return self.take(str(value))


def _dumps(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, default=str)


def clipped_text(text: Any) -> str:
    return _Budget(content_max_chars()).take(text if isinstance(text, str) else str(text))


def clipped_json(value: Any) -> str:
    """값을 예산 안으로 줄인 뒤 JSON 으로. 문자열은 그대로 자른다."""
    budget = _Budget(content_max_chars())
    return budget.take(value) if isinstance(value, str) else _dumps(budget.bound(value))


def _parts(message: Any, budget: _Budget) -> list[dict]:
    content = getattr(message, "content", message.get("content") if isinstance(message, dict) else message)
    parts: list[dict] = []
    for piece in (content if isinstance(content, list) else [content]):
        if isinstance(piece, str):
            if piece:
                parts.append({"type": "text", "content": budget.take(piece)})
        elif isinstance(piece, dict):
            if piece.get("type") in _IMAGE_PART_TYPES:
                parts.append({"type": "text", "content": IMAGE_MARK})
            elif piece.get("text"):
                parts.append({"type": "text", "content": budget.take(str(piece["text"]))})
    for call in getattr(message, "tool_calls", None) or []:
        parts.append({"type": "tool_call", "id": call.get("id"), "name": call.get("name"),
                      "arguments": budget.bound(call.get("args"))})
    if getattr(message, "type", None) == "tool":
        return [{"type": "tool_call_response", "id": getattr(message, "tool_call_id", None),
                 "response": " ".join(p["content"] for p in parts if p.get("type") == "text")}]
    return parts


def _role(message: Any) -> str:
    if isinstance(message, dict):
        return str(message.get("role") or "user")
    kind = getattr(message, "type", None)
    return _ROLES.get(kind, kind or "user")


def messages_json(messages: list) -> str:
    """GenAI 규약 모양 [{role, parts:[...]}] 의 JSON. 필드 전체에 한 예산을 쓴다."""
    budget = _Budget(content_max_chars())
    return _dumps([{"role": _role(m), "parts": _parts(m, budget)} for m in messages])


def output_json(message: Any, finish_reason: str | None) -> str:
    budget = _Budget(content_max_chars())
    out = {"role": "assistant", "parts": _parts(message, budget)}
    if finish_reason:
        out["finish_reason"] = finish_reason
    return _dumps([out])
