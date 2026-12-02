"""입력·출력 원문 보기. AI 서버가 개발 환경에서만 남기는 속성을 읽는다(운영에서는 없다고 보고 null).

속성 이름은 GenAI 규약의 새 이름과 옛 이름을 모두 읽는다. JSON 이면 파싱해서 준다.
"""

from __future__ import annotations

import json
from typing import Any

from tracer.model import Span, Trace

INPUT_KEYS = ("gen_ai.input.messages", "gen_ai.prompt", "gen_ai.tool.call.arguments", "app.request.query")
OUTPUT_KEYS = ("gen_ai.output.messages", "gen_ai.completion", "gen_ai.tool.call.result", "app.response.text")


def _value(v: Any) -> Any:
    if isinstance(v, str) and v[:1] in ("[", "{"):
        try:
            return json.loads(v)
        except ValueError:
            return v
    return v


def _first(s: Span, keys: tuple[str, ...]) -> Any:
    return next((_value(s.attrs[k]) for k in keys if s.attrs.get(k) not in (None, "")), None)


def span_io(s: Span) -> dict[str, Any] | None:
    inp, out = _first(s, INPUT_KEYS), _first(s, OUTPUT_KEYS)
    return None if inp is None and out is None else {"input": inp, "output": out}


def _trace_attr(t: Trace, key: str) -> str | None:
    runs = [s for s in t.spans if s.name == "agent.run"] + [s for s in t.spans if s.name != "agent.run"]
    return next((str(s.attrs[key]) for s in runs if s.attrs.get(key) not in (None, "")), None)


def query_of(t: Trace) -> str | None:
    return _trace_attr(t, "app.request.query")


def answer_of(t: Trace) -> str | None:
    return _trace_attr(t, "app.response.text")


def chatroom_of(t: Trace) -> str | None:
    return _trace_attr(t, "app.chatroom.id")


def preview(text: str | None, n: int) -> str | None:
    return text[:n] if text else None
