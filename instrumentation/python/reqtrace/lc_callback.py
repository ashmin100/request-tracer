"""LangChain 콜백을 SpanBuilder 이벤트로 바꾼다. astream_events 를 쓰지 않는 경로(ainvoke 그래프,
단일 모델 호출)도 채팅 경로와 같은 span 이름·속성 규칙을 얻는다.

콜백에는 부모 실행 번호(parent_run_id) 하나만 오므로 실행마다 부모를 기억해 두고,
astream_events 의 parent_ids(루트 → 바로 위 순서)를 직접 만든다.
"""

from __future__ import annotations

from typing import Any

from langchain_core.callbacks import AsyncCallbackHandler
from langchain_core.messages import AIMessage, AIMessageChunk


class SpanCallbackHandler(AsyncCallbackHandler):
    run_inline = True  # 실행 순서대로(시각이 맞게) 처리한다

    def __init__(self, builder) -> None:
        self._builder = builder
        self._parents: dict[str, str | None] = {}

    def _parent_ids(self, parent_run_id: Any) -> list[str]:
        chain, current = [], str(parent_run_id) if parent_run_id else None
        while current is not None and current not in chain:
            chain.append(current)
            current = self._parents.get(current)
        return list(reversed(chain))

    def _emit(self, kind: str, run_id: Any, parent_run_id: Any = None, name: str | None = None,
              data: dict | None = None, metadata: dict | None = None) -> None:
        key = str(run_id)
        if kind.endswith("_start"):
            self._parents[key] = str(parent_run_id) if parent_run_id else None
        self._builder.observe({
            "event": kind, "run_id": key, "parent_ids": self._parent_ids(self._parents.get(key)),
            "name": name or "-", "data": data or {}, "metadata": metadata or {},
        })

    # 체인(서브 에이전트 판정에 쓴다)
    async def on_chain_start(self, serialized, inputs, *, run_id, parent_run_id=None, metadata=None, **kw):
        name = kw.get("name") or (serialized or {}).get("name")
        self._emit("on_chain_start", run_id, parent_run_id, name, metadata=metadata)

    async def on_chain_end(self, outputs, *, run_id, **kw):
        self._emit("on_chain_end", run_id)

    async def on_chain_error(self, error, *, run_id, **kw):
        self._emit("on_chain_error", run_id, data={"error": error})

    # 모델
    async def on_chat_model_start(self, serialized, messages, *, run_id, parent_run_id=None, metadata=None, **kw):
        self._emit("on_chat_model_start", run_id, parent_run_id, kw.get("name"),
                   {"input": {"messages": messages}}, metadata)

    async def on_llm_new_token(self, token, *, chunk=None, run_id, **kw):
        message = getattr(chunk, "message", None) or AIMessageChunk(content=token)
        self._emit("on_chat_model_stream", run_id, data={"chunk": message})

    async def on_llm_end(self, response, *, run_id, **kw):
        generations = getattr(response, "generations", None) or [[]]
        first = generations[0][0] if generations and generations[0] else None
        message = getattr(first, "message", None) or AIMessage(getattr(first, "text", "") or "")
        self._emit("on_chat_model_end", run_id, data={"output": message})

    async def on_llm_error(self, error, *, run_id, **kw):
        self._emit("on_chat_model_error", run_id, data={"error": error})

    # 도구
    async def on_tool_start(self, serialized, input_str, *, run_id, parent_run_id=None, metadata=None,
                            inputs=None, **kw):
        name = kw.get("name") or (serialized or {}).get("name")
        self._emit("on_tool_start", run_id, parent_run_id, name,
                   {"input": inputs if inputs is not None else input_str}, metadata)

    async def on_tool_end(self, output, *, run_id, **kw):
        self._emit("on_tool_end", run_id, data={"output": output})

    async def on_tool_error(self, error, *, run_id, **kw):
        self._emit("on_tool_error", run_id, data={"error": error})
