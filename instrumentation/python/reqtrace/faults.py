"""원인 재현 스위치. TRACER_FAULTS_ENABLED=true 이고 요청 헤더 X-Fault 가 있을 때만 동작한다.

요청마다 FaultMiddleware 가 헤더 값을 context 에 묶고, 서버 코드는 정해진 지점에서
fault_sleep / raise_if 를 부르거나 LangChain 설정에 FaultCallbackHandler 를 붙인다.
스위치가 꺼져 있으면 모든 함수가 아무것도 하지 않는다.
"""

from __future__ import annotations

import asyncio
import contextvars
import os
import time
from typing import Any, Iterable, Mapping

FAULTS = frozenset({
    "slow_llm", "usage_wait", "big_parse", "hold", "guard_retry", "no_first_token", "tool_fail", "queue",
})
HEADER = "x-fault"

QUEUE_WAIT_SECONDS = 7
NO_FIRST_TOKEN_SECONDS = 130
SLOW_LLM_WARMUP_CHUNKS = 5  # slow_llm 이 생성 간격을 재는 조각 수(이 동안은 늦추지 않는다)

_now = time.monotonic

_fault: contextvars.ContextVar[str | None] = contextvars.ContextVar("reqtrace_fault", default=None)


def faults_enabled() -> bool:
    return os.getenv("TRACER_FAULTS_ENABLED", "").strip().lower() == "true"


def active_fault(headers: Mapping[str, str] | Iterable[tuple[bytes, bytes]]) -> str | None:
    """헤더에서 재현 스위치 값을 읽는다. 스위치가 꺼졌거나 모르는 값이면 None."""
    if not faults_enabled():
        return None
    items = headers.items() if isinstance(headers, Mapping) else headers
    for key, value in items:
        if isinstance(key, bytes):
            key, value = key.decode("latin-1"), value.decode("latin-1")
        if key.lower() == HEADER:
            name = value.strip().lower()
            return name if name in FAULTS else None
    return None


def bind_fault(name: str | None) -> None:
    _fault.set(name)


def current_fault() -> str | None:
    return _fault.get()


def _inside_langchain_run() -> bool:
    from reqtrace.spans import langchain_parent_run_id
    return langchain_parent_run_id() is not None


async def fault_sleep(name: str, seconds: float, *, inside_run_only: bool = False) -> float:
    """이 요청의 스위치가 name 이면 seconds 만큼 쉬고 쉰 시간을 돌려준다."""
    if current_fault() != name or (inside_run_only and not _inside_langchain_run()):
        return 0
    await asyncio.sleep(seconds)
    return seconds


def raise_if(name: str, error: BaseException) -> None:
    if current_fault() == name:
        raise error


class FaultMiddleware:
    """요청 헤더의 X-Fault 를 이 요청의 context 에 묶는 ASGI 미들웨어."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope.get("type") == "http":
            bind_fault(active_fault(scope.get("headers") or []))
        await self.app(scope, receive, send)


try:
    from langchain_core.callbacks import AsyncCallbackHandler
except ImportError:  # langchain 없이 쓰는 경우
    AsyncCallbackHandler = object  # type: ignore[assignment,misc]


class FaultCallbackHandler(AsyncCallbackHandler):  # type: ignore[misc,valid-type]
    """모델 호출 앞뒤에서 지연·실패를 만든다. 요청마다 새로 만들어 config["callbacks"] 에 넣는다.

    - queue: 모든 모델 호출 전 7초 대기, 그 LLM span 에 app.llm.queue_wait_ms
    - no_first_token: 첫 모델 호출이 130초 동안 조각 없이 기다리다 TimeoutError
    - slow_llm: 첫 몇 조각으로 생성 간격을 재고, 그 뒤 조각 i 를 "시작 + 2 × 간격 × i" 까지 늦춰 속도를 절반으로
    """

    raise_error = True

    def __init__(self) -> None:
        self._blocked_first = False
        # run_id → [첫 조각 시각, 받은 조각 수, 잰 생성 간격(재기 전 None)]
        self._pace: dict[Any, list] = {}

    async def on_chat_model_start(self, serialized: dict, messages: list, *, run_id, **kwargs: Any) -> None:
        fault = current_fault()
        if fault == "queue":
            await asyncio.sleep(QUEUE_WAIT_SECONDS)
            from reqtrace.span_builder import current_builder
            builder = current_builder()
            if builder is not None:
                builder.annotate(run_id, **{"app.llm.queue_wait_ms": QUEUE_WAIT_SECONDS * 1000})
        elif fault == "no_first_token" and not self._blocked_first:
            self._blocked_first = True
            await asyncio.sleep(NO_FIRST_TOKEN_SECONDS)
            raise TimeoutError(f"no chunk from model within {NO_FIRST_TOKEN_SECONDS}s")

    async def on_llm_new_token(self, token: str, *, run_id, **kwargs: Any) -> None:
        if current_fault() != "slow_llm":
            return
        # 모델 서버는 소비와 상관없이 조각을 쌓아 두므로, 쉬기 시작하면 다음 조각은 이미 와 있어
        # 간격이 0 으로 재진다. 그래서 쉬기 전 첫 조각들로 생성 간격을 재고, 그 뒤로는 일정에 맞춰 늦춘다.
        now = _now()
        pace = self._pace.setdefault(run_id, [now, 0, None])
        pace[1] += 1
        index = pace[1] - 1
        if pace[2] is None:
            if index < SLOW_LLM_WARMUP_CHUNKS:
                return
            pace[2] = (now - pace[0]) / index
        delay = pace[0] + 2 * pace[2] * index - now
        if delay > 0:
            await asyncio.sleep(delay)
