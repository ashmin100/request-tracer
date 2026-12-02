"""이벤트로 잡히지 않는 구간(ES 쓰기, 파일 내려받기, 파싱, 답 붙잡기)과 시각 표시 헬퍼.

부모 찾는 순서
1. 지금 LangChain 실행(도구 등) 안이고 SpanBuilder 가 그 실행의 span 을 알면 그 아래
2. SpanBuilder 가 열려 있으면 agent.run 아래
3. 아니면 지금 OpenTelemetry context(예: FastAPI 서버 span) 아래
"""

from __future__ import annotations

import asyncio
import re
import functools
import itertools
import sys
from contextlib import asynccontextmanager, contextmanager
from typing import Any, Iterator

from opentelemetry import context as otel_context
from opentelemetry import trace
from opentelemetry.trace import Span, SpanKind, Status, StatusCode

from reqtrace._inflight import emit_marker
from reqtrace._text import clipped_json, content_enabled, error_text
from reqtrace.otel_setup import get_tracer
from reqtrace.span_builder import SpanBuilder, current_builder

RETRIEVAL_DOCS_LIMIT = 10
RETRIEVAL_PREVIEW_CHARS = 80

# 도구 시작 이벤트가 스트림 소비 쪽에 아직 안 닿았을 수 있어 잠깐 기다리는 상한
_PARENT_WAIT_STEPS = 20
_PARENT_WAIT_SECONDS = 0.005


def langchain_parent_run_id() -> Any:
    """지금 코드가 돌고 있는 LangChain 실행의 run_id. LangChain 밖이거나 없으면 None."""
    try:
        from langchain_core.runnables.config import var_child_runnable_config
    except ImportError:
        return None
    config = var_child_runnable_config.get() or {}
    return getattr(config.get("callbacks"), "parent_run_id", None)


def _parent_context() -> otel_context.Context | None:
    builder = current_builder()
    if builder is None:
        return None
    return builder.context_for_run(langchain_parent_run_id()) or builder.run_context()


async def _parent_context_async() -> otel_context.Context | None:
    builder = current_builder()
    run_id = langchain_parent_run_id()
    if builder is not None and run_id is not None:
        for _ in range(_PARENT_WAIT_STEPS):
            ctx = builder.context_for_run(run_id)
            if ctx is not None:
                return ctx
            await asyncio.sleep(_PARENT_WAIT_SECONDS)
    return _parent_context()


@contextmanager
def _run_span(name: str, attributes: dict | None, kind: SpanKind, parent) -> Iterator[Span]:
    attrs = {k: v for k, v in (attributes or {}).items() if v is not None}
    tracer = get_tracer()
    parent = parent if parent is not None else otel_context.get_current()
    with tracer.start_as_current_span(name, context=parent, kind=kind, attributes=attrs,
                                      record_exception=False, set_status_on_exception=False) as s:
        emit_marker(tracer, s, parent, name)
        try:
            yield s
        except BaseException as e:
            # record_http_status 가 이미 "HTTP 401: ..." 로 정해 둔 오류 문구가 있으면 그대로 둔다
            status = getattr(s, "status", None)
            message = status.description if status is not None and status.status_code == StatusCode.ERROR \
                and status.description else error_text(e)
            s.set_status(Status(StatusCode.ERROR, message))
            s.add_event("exception", attributes={"exception.type": type(e).__name__, "exception.message": message})
            raise


def span(name: str, attributes: dict | None = None, kind: SpanKind = SpanKind.INTERNAL):
    """동기 구간 span. 블록 안의 자동 계측 span(httpx 등)은 이 span 아래에 붙는다."""
    return _run_span(name, attributes, kind, _parent_context())


@asynccontextmanager
async def aspan(name: str, attributes: dict | None = None, kind: SpanKind = SpanKind.INTERNAL):
    """비동기 구간 span. 도구 안이면 도구 span 을 찾을 때까지 잠깐(최대 0.1초) 기다린다."""
    with _run_span(name, attributes, kind, await _parent_context_async()) as s:
        yield s


def traced(name: str, attributes=None, kind: SpanKind = SpanKind.INTERNAL, result_attributes=None):
    """함수 전체를 span 하나로 감싸는 데코레이터(동기·비동기 모두).

    attributes: dict, 또는 (args, kwargs) -> dict. result_attributes: 결과 -> dict (결과 수 등).
    """
    def attrs_for(args, kwargs):
        return attributes(args, kwargs) if callable(attributes) else attributes

    def after(s, result):
        if result_attributes is not None and s.is_recording():
            s.set_attributes({k: v for k, v in result_attributes(result).items() if v is not None})

    def decorate(fn):
        if asyncio.iscoroutinefunction(fn):
            @functools.wraps(fn)
            async def awrapper(*args, **kwargs):
                async with aspan(name, attrs_for(args, kwargs), kind) as s:
                    result = await fn(*args, **kwargs)
                    after(s, result)
                    return result
            return awrapper

        @functools.wraps(fn)
        def wrapper(*args, **kwargs):
            with span(name, attrs_for(args, kwargs), kind) as s:
                result = fn(*args, **kwargs)
                after(s, result)
                return result
        return wrapper
    return decorate


def retrieval_documents(result, fields) -> dict:
    """검색·재정렬 결과 앞 RETRIEVAL_DOCS_LIMIT 건 → {"app.retrieval.documents": JSON}. traced 의 result_attributes 용.

    JSON 은 [{"title", "score", "id", "preview"}] 이고, TRACE_CONTENT_ENABLED=true 일 때만 남긴다. fields(item) 가
    (제목, 점수, id, 본문) 을 돌려주며, preview 는 본문의 공백을 하나로 줄인 앞 RETRIEVAL_PREVIEW_CHARS 자다.
    글자 값은 원문 기록과 같은 규칙(길이 상한, base64 이미지 치환)을 거친다.
    꺼내지 못한 항목은 건너뛰고, 어떤 경우에도 예외를 내지 않는다(감싼 호출에 영향 없게).
    """
    if not content_enabled():
        return {}
    try:
        docs = []
        for item in itertools.islice(result or [], RETRIEVAL_DOCS_LIMIT):
            try:
                title, score, doc_id, text = fields(item)
                docs.append({"title": None if title is None else str(title),
                             "score": None if score is None else float(score),
                             "id": None if doc_id is None else str(doc_id),
                             "preview": None if text is None else " ".join(str(text).split())[:RETRIEVAL_PREVIEW_CHARS]})
            except Exception:
                continue
        return {"app.retrieval.documents": clipped_json(docs)}
    except Exception:
        return {}


async def stage(name: str, awaitable, attributes: dict | None = None, result_attributes=None,
                kind: SpanKind = SpanKind.INTERNAL):
    """호출 한 번을 구간으로 감싼다: result = await stage("chunk", f(), result_attributes=lambda r: {...})."""
    async with aspan(name, attributes, kind) as s:
        result = await awaitable
        if result_attributes is not None and s.is_recording():
            s.set_attributes({k: v for k, v in result_attributes(result).items() if v is not None})
        return result


def callback_handlers() -> list:
    """지금 요청의 콜백 방식 SpanBuilder 에 이벤트를 넣는 LangChain 콜백. 없거나 이벤트 방식이면 빈 목록."""
    builder = current_builder()
    return [builder.callback()] if builder is not None and builder.callback_mode else []


def trace_route(root_name: str, attributes=None, builder_kwargs=None):
    """경로(또는 백그라운드 작업) 함수 하나를 SpanBuilder 하나로 감싼다. 추적이 꺼져 있으면 그대로 부른다.

    결과가 스트리밍 응답(body_iterator 가 있는 것)이면 본문을 다 보낸 뒤(끊기면 그때) 닫는다.
    attributes: dict, 또는 (args, kwargs) -> dict(요청 번호처럼 호출 시점 값).
    builder_kwargs: (args, kwargs) -> SpanBuilder 추가 인자(provider_override 등).
    """
    from reqtrace.otel_setup import tracing_enabled

    def decorate(fn):
        @functools.wraps(fn)
        async def wrapper(*args, **kwargs):
            if not tracing_enabled():
                return await fn(*args, **kwargs)
            attrs = attributes(args, kwargs) if callable(attributes) else attributes
            extra = builder_kwargs(args, kwargs) if builder_kwargs is not None else {}
            builder = SpanBuilder(root_name=root_name, attributes=attrs, callback_mode=True, **extra)
            builder.start_run()
            try:
                result = await fn(*args, **kwargs)
            except BaseException as e:
                builder.close_all(e)
                raise
            body = getattr(result, "body_iterator", None)
            if body is None:
                builder.close_all()
                return result

            async def closing_body():
                try:
                    async for chunk in body:
                        yield chunk
                finally:
                    builder.close_all(sys.exc_info()[1])

            result.body_iterator = closing_body()
            return result
        wrapper.__reqtrace_root__ = root_name
        return wrapper
    return decorate


# ── 이름이 정해진 구간 ───────────────────────────────────
def es_write(target: str, docs: int | None = None):
    return span("es.write", {"app.es.target": target, "app.es.docs": docs}, SpanKind.CLIENT)


def file_download(ext: str | None = None):
    return span("file.download", {"app.file.ext": ext}, SpanKind.CLIENT)


def parse(ext: str, size: int | None = None):
    return span(f"parse {ext or 'unknown'}", {"app.file.ext": ext, "app.file.bytes": size})


def stream_hold():
    return span("stream.hold")


_HTTP_BODY_CHARS = 200


def record_http_status(span_: Span, status: int, body: str | None = None) -> None:
    """자동 계측이 없는 HTTP 호출(aiohttp 등)의 응답 상태를 남긴다. 4xx/5xx 면 ERROR 와
    "HTTP {상태}: 본문 앞 200자" 문구. 블록 안에서 그 뒤 예외가 나도 이 문구를 유지한다."""
    span_.set_attribute("http.response.status_code", status)
    if status >= 400:
        span_.set_status(Status(StatusCode.ERROR, f"HTTP {status}: {(body or '')[:_HTTP_BODY_CHARS]}".rstrip(": ")))


# ── 시각 표시(기본은 agent.run 에 남는다) ─────────────────
def _mark(name: str, attrs: dict, on_run_span: bool = False) -> None:
    builder = current_builder()
    if builder is not None:
        ctx = builder.context_for_run(langchain_parent_run_id()) if on_run_span else None
        if ctx is not None:  # 지금 실행 중인 LangChain 실행(도구 등)의 span
            trace.get_current_span(ctx).add_event(name, attributes={k: v for k, v in attrs.items() if v is not None})
            return
        builder.mark(name, **attrs)
    else:
        current = trace.get_current_span()
        if current.is_recording():
            current.add_event(name, attributes={k: v for k, v in attrs.items() if v is not None})


def guard_retry(reason: str, retry_no: int) -> None:
    """검사 단계가 답을 버리고 모델을 다시 불렀다."""
    _mark("guard.retry", {"reason": reason, "retry_no": retry_no})


def tool_error_swallowed(tool: str | None, error_type: str) -> None:
    """도구가 실패를 결과 문자열로 바꿔 실행을 이어 갔다. 도구 안에서 부르면 그 도구 span 에,
    아니면(미들웨어 등) agent.run 에 남는다. error_type 은 종류만(원문 금지)."""
    _mark("tool.error_swallowed", {"gen_ai.tool.name": tool, "exception.type": error_type}, on_run_span=True)


def stream_first_chunk() -> None:
    """답 글자를 사용자에게 처음 보냈다(답 블록마다 한 번)."""
    _mark("stream.first_chunk_to_user", {})


# ── 금지어·개인정보 사전 검사 ─────────────────────────────
_PRECHECK_WORDS_MAX = 20
_PRECHECK_WORD_CHARS = 50


def precheck_span(source: str, text_chars: int | None = None):
    """업로드 전 금지어·개인정보 검사 구간(content.precheck). 결과는 record_precheck 로 남긴다.

    차단은 정책 결과라 span 을 ERROR 로 만들지 않는다. 호출하는 쪽이 차단 예외를 블록 밖에서 다시 던진다.
    """
    return span("content.precheck", {"app.precheck.source": source, "app.precheck.text_chars": text_chars})


def record_precheck(span_: Span, block_words, pii_counts: dict | None, blocked: bool) -> None:
    """검사 결과를 span 에 남긴다. 개인정보는 종류별 건수만, 검출된 값·원문은 싣지 않는다.

    block_words: 걸린 금지어({단어: 횟수} 또는 단어 목록). 최대 20개, 단어당 50자.
    pii_counts: {개인정보 종류: 건수}
    """
    if not span_.is_recording():
        return
    words = [str(w) for w in block_words or []]
    pii = {str(k): int(v or 0) for k, v in (pii_counts or {}).items()}
    attrs = {
        "app.precheck.blocked": bool(blocked),
        "app.precheck.block_word_count": len(words),
        "app.precheck.block_words": [w[:_PRECHECK_WORD_CHARS] for w in words[:_PRECHECK_WORDS_MAX]],
        "app.precheck.pii_total": sum(pii.values()),
    }
    for kind, count in pii.items():
        attrs[f"app.precheck.pii.{re.sub(r'[^0-9A-Za-z_가-힣]+', '_', kind)}"] = count
    span_.set_attributes(attrs)
