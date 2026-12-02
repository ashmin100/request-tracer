"""LangChain astream_events(v2) 이벤트를 OpenTelemetry span 트리로 바꾼다.

이벤트마다 붙는 run_id 로 span 을 열고 닫고, parent_ids 를 거꾸로 따라가 span 이 있는
가장 가까운 조상을 부모로 삼는다. 그래프 노드처럼 span 을 만들지 않는 실행은 건너뛰므로
"agent.run → execute_tool → 도구 안 chat" 처럼 보고 싶은 단계만 남는다.

스트리밍을 깨지 않도록 observe 는 예외를 밖으로 내보내지 않는다. SSE 처럼 응답 중간에
끊길 수 있는 곳에서는 generator 의 finally 에서 close_all 을 불러 열린 span 을 모두 닫는다.
클라이언트가 끊은 경우(CancelledError, GeneratorExit)는 오류가 아니라 중단으로 남긴다.
"""

from __future__ import annotations

import asyncio
import contextvars
import logging
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from opentelemetry import context as otel_context
from opentelemetry import trace
from opentelemetry.trace import Span, SpanKind, Status, StatusCode

from reqtrace._inflight import emit_marker
from reqtrace._text import char_len, clipped_json, clipped_text, content_enabled, error_text, messages_json, \
    output_json
from reqtrace.otel_setup import get_tracer

logger = logging.getLogger(__name__)

# 사용자가 연결을 끊어 생기는 예외. 서버 오류가 아니므로 span 을 ERROR 로 만들지 않는다.
_CANCEL_ERRORS = (asyncio.CancelledError, GeneratorExit)

_current: contextvars.ContextVar["SpanBuilder | None"] = contextvars.ContextVar("reqtrace_builder", default=None)


def current_builder() -> "SpanBuilder | None":
    """지금 요청에서 열려 있는 SpanBuilder. 도구·미들웨어 안의 헬퍼가 부모를 찾을 때 쓴다."""
    return _current.get()


@dataclass
class _Run:
    span: Span
    kind: str                       # llm / tool / subagent
    agent: str
    started_ns: int = field(default_factory=time.monotonic_ns)
    first_token_ns: int | None = None
    tool_name: str | None = None    # kind == "tool" 일 때 도구 이름


class SpanBuilder:
    def __init__(self, tracer: trace.Tracer | None = None, root_name: str = "agent.run",
                 attributes: dict[str, Any] | None = None, provider_override: str | None = None,
                 skill_resolver: Callable[[str, Any], str | None] | None = None, callback_mode: bool = False):
        """provider_override: LangChain 이 알려 주는 제공자 대신 쓸 값. OpenAI 호환 클라이언트로
        사내 모델 서버를 부르면 제공자가 openai 로 잡히므로 호출하는 쪽이 바로잡는다.

        skill_resolver(도구 이름, 도구 인자) -> 스킬 이름 | None: 도구 호출이 어떤 스킬을 실제로 쓴
        것인지 알려 준다. 값이 나오면 그 도구 span·속한 subagent span 에 app.skill.name, agent.run 에
        지금까지 쓴 스킬 목록 app.skills.used 를 남긴다. 판정 규칙(경로 등)은 호출하는 쪽이 정한다.

        callback_mode: astream_events 대신 LangChain 콜백(callback())으로 이벤트를 받는 경로. 이 builder 가
        현재일 때만 callback_handlers() 가 핸들러를 돌려준다(이벤트 방식 경로에서 같은 호출이 두 번 잡히지 않게).
        """
        self._tracer = tracer or get_tracer()
        self._provider_override = provider_override
        self._skill_resolver = skill_resolver
        self._skills_used: list[str] = []
        self.callback_mode = callback_mode
        self._callback_handler = None
        self._content = content_enabled()  # 입력·출력 원문 기록(요청마다 한 번 읽는다)
        self._root_name = root_name
        self._root_attrs = dict(attributes or {})
        self._outer = otel_context.get_current()
        # 요청 단위 속성(요청 번호 등)은 바깥 span(보통 서버 span)에도 남긴다. agent.run 이 생기기 전에
        # 실패한 요청도 이 번호로 찾을 수 있게.
        self._outer_span = trace.get_current_span()
        if self._outer_span.is_recording():
            self._outer_span.set_attributes(_clean(self._root_attrs))
        self._root: Span | None = None
        self._runs: dict[str, _Run] = {}
        self._tool_ids: set[str] = set()
        self._phases: dict[str, Span] = {}
        self._closed = False
        _current.set(self)

    # ── 수집 ──────────────────────────────────────────────
    def observe(self, event: dict) -> None:
        try:
            handler = _HANDLERS.get(event.get("event"))
            if handler is not None and not self._closed:
                handler(self, event)
        except Exception:
            logger.warning("[reqtrace] observe 실패 (%s)", event.get("event"), exc_info=True)

    def mark(self, event_name: str, **attrs: Any) -> None:
        """실행 전체(agent.run)에 시각 표시를 남긴다. 예: guard.retry, stream.first_chunk_to_user."""
        if not self._closed:
            self._ensure_root().add_event(event_name, attributes=_clean(attrs))

    def callback(self):
        """이 builder 에 이벤트를 넣는 LangChain 콜백 핸들러(요청마다 하나)."""
        if self._callback_handler is None:
            from reqtrace.lc_callback import SpanCallbackHandler
            self._callback_handler = SpanCallbackHandler(self)
        return self._callback_handler

    def start_run(self) -> None:
        """이벤트가 오기 전에 루트 span 을 연다(경로 전체를 루트로 덮을 때)."""
        if not self._closed:
            self._ensure_root()

    def set_content(self, key: str, text: Any) -> None:
        """agent.run 에 원문(질문·최종 답 등)을 남긴다. TRACE_CONTENT_ENABLED=true 일 때만, 길이 상한 적용."""
        if self._content and not self._closed and text is not None:
            self._ensure_root().set_attribute(key, clipped_text(text))

    def annotate(self, run_id: Any, **attrs: Any) -> None:
        """진행 중인 실행(run_id)의 span 에 속성을 더한다. 키에 점이 있으면 dict 로 풀어 넘긴다."""
        run = self._runs.get(str(run_id))
        if run is not None:
            run.span.set_attributes(_clean(attrs))

    def begin(self, name: str, **attrs: Any) -> None:
        """이벤트로 잡히지 않는 구간(agent.prepare, stream.hold)을 연다. 같은 이름이 열려 있으면 무시."""
        if self._closed or name in self._phases:
            return
        parent = trace.set_span_in_context(self._root) if self._root is not None else self._outer
        self._phases[name] = self._tracer.start_span(name, context=parent, attributes=_clean(attrs))
        emit_marker(self._tracer, self._phases[name], parent, name)

    def end(self, name: str) -> None:
        span = self._phases.pop(name, None)
        if span is not None:
            span.end()

    def context_for_run(self, run_id: Any) -> otel_context.Context | None:
        """LangChain 실행 안의 코드가 붙을 부모 context. 그 실행의 span 이 없으면 None."""
        run = self._runs.get(str(run_id)) if run_id is not None else None
        return trace.set_span_in_context(run.span) if run is not None else None

    def run_context(self) -> otel_context.Context:
        return trace.set_span_in_context(self._ensure_root())

    def close_all(self, error: BaseException | None = None) -> None:
        """열린 span 을 모두 닫는다. 여러 번 불려도 된다.

        error 가 클라이언트 중단(CancelledError, GeneratorExit)이면 ERROR 대신 가장 바깥 span 에
        app.request.cancelled 와 request.cancelled 이벤트를 남긴다. 그 밖의 예외는 모두 ERROR.
        """
        if self._closed:
            return
        self._closed = True
        try:
            for run in self._runs.values():
                if run.kind == "llm":
                    run.span.set_attribute("app.llm.first_token_received", run.first_token_ns is not None)
            open_spans = [r.span for r in reversed(list(self._runs.values()))]
            open_spans += list(reversed(list(self._phases.values())))
            if self._root is not None:
                open_spans.append(self._root)
            cancelled = isinstance(error, _CANCEL_ERRORS)
            if cancelled:
                outermost = open_spans[-1] if open_spans else self._outer_span
                outermost.set_attribute("app.request.cancelled", True)
                outermost.add_event("request.cancelled")
            for span in open_spans:
                if error is not None and not cancelled:
                    _set_error(span, error)
                span.end()
            self._runs.clear()
            self._phases.clear()
        finally:
            if _current.get() is self:
                _current.set(None)

    # ── 내부 ──────────────────────────────────────────────
    def _ensure_root(self) -> Span:
        if self._root is None:
            self._root = self._tracer.start_span(self._root_name, context=self._outer,
                                                 attributes=_clean(self._root_attrs))
            emit_marker(self._tracer, self._root, self._outer, self._root_name)
        return self._root

    def _parent(self, parent_ids: list) -> tuple[otel_context.Context, _Run | None]:
        for pid in reversed(parent_ids or []):
            run = self._runs.get(str(pid))
            if run is not None:
                return trace.set_span_in_context(run.span), run
        return trace.set_span_in_context(self._ensure_root()), None

    def _start(self, event: dict, name: str, kind: str, span_kind: SpanKind, attrs: dict, agent: str) -> _Run:
        ctx, _ = self._parent(event.get("parent_ids"))
        span = self._tracer.start_span(name, context=ctx, kind=span_kind, attributes=_clean(attrs))
        emit_marker(self._tracer, span, ctx, name)
        run = _Run(span=span, kind=kind, agent=agent)
        self._runs[str(event["run_id"])] = run
        return run

    def _agent_of(self, event: dict) -> str:
        meta = event.get("metadata") or {}
        if meta.get("lc_agent_name"):
            return meta["lc_agent_name"]
        _, parent = self._parent(event.get("parent_ids"))
        return parent.agent if parent else "main"

    def _nearest_tool_name(self, event: dict) -> str | None:
        """도구 안 호출이면 가장 가까운 execute_tool 의 도구 이름."""
        for pid in reversed(event.get("parent_ids") or []):
            run = self._runs.get(str(pid))
            if run is not None and run.kind == "tool":
                return run.tool_name
        return None

    def _in_tool(self, event: dict) -> bool:
        return any(str(pid) in self._tool_ids for pid in event.get("parent_ids") or [])

    def _pop(self, event: dict) -> _Run | None:
        return self._runs.pop(str(event.get("run_id")), None)

    # LLM
    def _on_chat_start(self, event: dict) -> None:
        if str(event.get("run_id")) in self._runs:  # 같은 호출을 두 핸들러가 알려도 span 은 하나
            return
        meta = event.get("metadata") or {}
        data = event.get("data") or {}
        model = meta.get("ls_model_name") or event.get("name") or "unknown"
        messages = _flatten_messages((data.get("input") or {}).get("messages"))
        attrs = {
            "gen_ai.operation.name": "chat",
            "gen_ai.request.model": model,
            "gen_ai.provider.name": self._provider_override or meta.get("ls_provider"),
            "gen_ai.request.temperature": meta.get("ls_temperature"),
            "gen_ai.request.max_tokens": meta.get("ls_max_tokens"),
            "app.agent.name": self._agent_of(event),
            "app.agent.layer": "in_tool" if self._in_tool(event) else "main",
            "app.request.chars": sum(char_len(m) for m in messages),
            "app.request.messages": len(messages),
            "app.llm.parent_tool": self._nearest_tool_name(event),
            "app.input.images": sum(_image_count(m) for m in messages),
        }
        if self._content:
            attrs["gen_ai.input.messages"] = messages_json(messages)
        self._start(event, f"chat {model}", "llm", SpanKind.CLIENT, attrs, attrs["app.agent.name"])

    def _on_chat_stream(self, event: dict) -> None:
        run = self._runs.get(str(event.get("run_id")))
        if run is None or run.first_token_ns is not None:
            return
        chunk = (event.get("data") or {}).get("chunk")
        if not (getattr(chunk, "content", None) or getattr(chunk, "tool_call_chunks", None)):
            return
        run.first_token_ns = time.monotonic_ns()
        ttft_ms = (run.first_token_ns - run.started_ns) // 1_000_000
        run.span.add_event("first_token", attributes={"app.llm.ttft_ms": ttft_ms})
        run.span.set_attribute("app.llm.ttft_ms", ttft_ms)

    def _on_chat_end(self, event: dict) -> None:
        run = self._pop(event)
        if run is None:
            return
        out = (event.get("data") or {}).get("output")
        usage = getattr(out, "usage_metadata", None) or {}
        resp = getattr(out, "response_metadata", None) or {}
        attrs = {
            "gen_ai.usage.input_tokens": usage.get("input_tokens"),
            "gen_ai.usage.output_tokens": usage.get("output_tokens"),
            "gen_ai.response.model": resp.get("model_name") or resp.get("model"),
            "app.llm.tool_calls": len(getattr(out, "tool_calls", None) or []),
            "app.llm.first_token_received": run.first_token_ns is not None,
        }
        finish = resp.get("finish_reason") or resp.get("stop_reason")
        if finish:
            attrs["gen_ai.response.finish_reasons"] = [str(finish)]
        if self._content and out is not None:
            attrs["gen_ai.output.messages"] = output_json(out, str(finish) if finish else None)
        out_tokens = usage.get("output_tokens")
        # 캐시·추론 토큰은 제공자가 알려 줄 때만 남긴다(없으면 속성을 만들지 않음)
        in_details = usage.get("input_token_details") or {}
        out_details = usage.get("output_token_details") or {}
        attrs["gen_ai.usage.cache_read_input_tokens"] = in_details.get("cache_read")
        attrs["gen_ai.usage.cache_creation_input_tokens"] = in_details.get("cache_creation")
        attrs["gen_ai.usage.reasoning_output_tokens"] = out_details.get("reasoning")
        if out_tokens and run.first_token_ns is not None:
            gen_s = (time.monotonic_ns() - run.first_token_ns) / 1e9
            if gen_s > 0:
                attrs["app.llm.tokens_per_sec"] = round(out_tokens / gen_s, 2)
        run.span.set_attributes(_clean(attrs))
        run.span.end()

    def _on_chat_error(self, event: dict) -> None:
        run = self._pop(event)
        if run is None:
            return
        run.span.set_attribute("app.llm.first_token_received", run.first_token_ns is not None)
        error = (event.get("data") or {}).get("error")
        _set_error(run.span, error if isinstance(error, BaseException) else RuntimeError(str(error)))
        run.span.end()

    # 도구
    def _on_tool_start(self, event: dict) -> None:
        name = event.get("name") or "-"
        args = (event.get("data") or {}).get("input")
        attrs = {
            "gen_ai.operation.name": "execute_tool",
            "gen_ai.tool.name": name,
            "app.agent.name": self._agent_of(event),
            "app.tool.args_chars": char_len(args),
        }
        if self._content and args is not None:
            attrs["gen_ai.tool.call.arguments"] = clipped_json(args)
        run = self._start(event, f"execute_tool {name}", "tool", SpanKind.INTERNAL, attrs, attrs["app.agent.name"])
        run.tool_name = name
        self._tool_ids.add(str(event["run_id"]))
        self._record_skill(event, run, name, args)

    def _record_skill(self, event: dict, run: _Run, tool: str, args: Any) -> None:
        if self._skill_resolver is None:
            return
        try:
            skill = self._skill_resolver(tool, args)
        except Exception:
            logger.warning("[reqtrace] skill_resolver 실패 (%s)", tool, exc_info=True)
            return
        if not skill:
            return
        run.span.set_attribute("app.skill.name", skill)
        subagent = next((r for pid in reversed(event.get("parent_ids") or [])
                         if (r := self._runs.get(str(pid))) is not None and r.kind == "subagent"), None)
        if subagent is not None:
            subagent.span.set_attribute("app.skill.name", skill)
        if skill not in self._skills_used:
            self._skills_used.append(skill)
            self._ensure_root().set_attribute("app.skills.used", list(self._skills_used))

    def _on_tool_end(self, event: dict) -> None:
        run = self._pop(event)
        if run is None:
            return
        out = (event.get("data") or {}).get("output")
        failed = getattr(out, "status", None) == "error"
        run.span.set_attributes({"app.tool.output_chars": char_len(out),
                                 "app.tool.status": "error" if failed else "success"})
        if self._content and out is not None:
            run.span.set_attribute("gen_ai.tool.call.result", clipped_json(getattr(out, "content", out)))
        if failed:
            run.span.set_status(Status(StatusCode.ERROR))
        run.span.end()

    def _on_tool_error(self, event: dict) -> None:
        run = self._pop(event)
        if run is None:
            return
        error = (event.get("data") or {}).get("error")
        run.span.set_attribute("app.tool.status", "error")
        _set_error(run.span, error if isinstance(error, BaseException) else RuntimeError(str(error)))
        run.span.end()

    # 서브 에이전트: 실행 이름이 에이전트 이름과 같은 체인이 그 에이전트의 시작이다
    def _on_chain_start(self, event: dict) -> None:
        agent = (event.get("metadata") or {}).get("lc_agent_name")
        if not agent or event.get("name") != agent:
            return
        _, parent = self._parent(event.get("parent_ids"))
        if parent is not None and parent.kind == "subagent" and parent.agent == agent:
            return
        self._start(event, f"subagent {agent}", "subagent", SpanKind.INTERNAL, {"app.agent.name": agent}, agent)

    def _on_chain_end(self, event: dict) -> None:
        run = self._runs.get(str(event.get("run_id")))
        if run is not None and run.kind == "subagent":
            self._pop(event).span.end()

    def _on_chain_error(self, event: dict) -> None:
        run = self._runs.get(str(event.get("run_id")))
        if run is not None and run.kind == "subagent":
            error = (event.get("data") or {}).get("error")
            if isinstance(error, BaseException) and not isinstance(error, _CANCEL_ERRORS):
                _set_error(run.span, error)
            self._pop(event).span.end()


_HANDLERS = {
    "on_chat_model_start": SpanBuilder._on_chat_start,
    "on_chat_model_stream": SpanBuilder._on_chat_stream,
    "on_chat_model_end": SpanBuilder._on_chat_end,
    "on_chat_model_error": SpanBuilder._on_chat_error,
    "on_tool_start": SpanBuilder._on_tool_start,
    "on_tool_end": SpanBuilder._on_tool_end,
    "on_tool_error": SpanBuilder._on_tool_error,
    "on_chain_start": SpanBuilder._on_chain_start,
    "on_chain_end": SpanBuilder._on_chain_end,
    "on_chain_error": SpanBuilder._on_chain_error,
}


def _set_error(span: Span, error: BaseException) -> None:
    text = error_text(error)
    span.set_status(Status(StatusCode.ERROR, text))
    span.add_event("exception", attributes={"exception.type": type(error).__name__, "exception.message": text})


def _clean(attrs: dict) -> dict:
    """OTel 이 받을 수 있는 값만 남긴다(None 제거)."""
    return {k: v for k, v in attrs.items() if v is not None}


def _flatten_messages(messages: Any) -> list:
    if not messages:
        return []
    if isinstance(messages, list) and messages and isinstance(messages[0], list):
        return [m for batch in messages for m in batch]
    return list(messages) if isinstance(messages, list) else [messages]


def _image_count(message: Any) -> int:
    content = getattr(message, "content", None)
    if not isinstance(content, list):
        return 0
    return sum(1 for p in content if isinstance(p, dict) and p.get("type") in ("image_url", "image"))


class NoopBuilder:
    """추적이 꺼졌을 때의 빈 builder. 아무것도 만들지 않고 current_builder() 에도 등록되지 않는다."""

    def observe(self, event: dict) -> None:
        pass

    def mark(self, event_name: str, **attrs: Any) -> None:
        pass

    def annotate(self, run_id: Any, **attrs: Any) -> None:
        pass

    def set_content(self, key: str, text: Any) -> None:
        pass

    def begin(self, name: str, **attrs: Any) -> None:
        pass

    def end(self, name: str) -> None:
        pass

    def close_all(self, error: BaseException | None = None) -> None:
        pass


def start_builder(**kwargs: Any) -> "SpanBuilder | NoopBuilder":
    """OTEL_TRACING_ENABLED=true 면 SpanBuilder, 아니면 NoopBuilder. 인자는 SpanBuilder 와 같다."""
    from reqtrace.otel_setup import tracing_enabled

    return SpanBuilder(**kwargs) if tracing_enabled() else NoopBuilder()
