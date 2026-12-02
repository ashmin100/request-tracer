"""span 에 싣는 글자를 다루는 규칙. 원문은 싣지 않고 길이·종류만 남긴다."""

from __future__ import annotations

import json
import os
from typing import Any

ERROR_MAX_CHARS = 500
PREVIEW_MAX_CHARS = 200


def content_enabled() -> bool:
    return os.getenv("TRACE_CONTENT_ENABLED", "").strip().lower() == "true"


def error_text(error: BaseException) -> str:
    detail = str(error).strip()
    if len(detail) > ERROR_MAX_CHARS:
        detail = detail[:ERROR_MAX_CHARS] + "..."
    return f"{type(error).__name__}: {detail}" if detail else type(error).__name__


def char_len(value: Any) -> int:
    """메시지·도구 결과의 글자 수. 객체면 content 를 본다."""
    if value is None:
        return 0
    content = getattr(value, "content", value)
    if isinstance(content, str):
        return len(content)
    try:
        return len(json.dumps(content, ensure_ascii=False, default=str))
    except (TypeError, ValueError):
        return len(str(content))
