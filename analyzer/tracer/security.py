"""데이터 보안 집계. 요청(trace) 단위로만 센다. 사용자·계정 단위 집계는 만들지 않는다."""

from __future__ import annotations

import os
import re
from collections import defaultdict
from typing import Literal

from pydantic import BaseModel

from tracer.model import Span, Trace
from tracer.spans import is_llm, is_tool, num, text, tool_name

UNKNOWN_PROVIDER = "(제공자 미기록)"


class Egress(BaseModel):
    target: str
    kind: Literal["llm", "search", "internal_llm"]
    calls: int
    chars_sent: int


class SecuritySummary(BaseModel):
    external_calls: int
    internal_only_ratio: float
    redacted: dict[str, int]
    content_enabled: bool
    egress: list[Egress]


def internal_providers_from_env() -> set[str]:
    raw = os.getenv("INTERNAL_LLM_PROVIDERS", "vllm,local")
    return {p.strip().lower() for p in raw.split(",") if p.strip()}


def web_search_tools_from_env() -> re.Pattern[str]:
    raw = os.getenv("WEB_SEARCH_TOOLS", "web_search,tavily,internet_search,google_search,bing_search")
    return re.compile("|".join(re.escape(x.strip()) for x in raw.split(",") if x.strip()), re.I)


def provider(s: Span) -> str | None:
    p = text(s, "gen_ai.provider.name") or text(s, "gen_ai.system")
    return p.lower() if p else None


def classify(s: Span, internal: set[str], web: re.Pattern[str]) -> tuple[str, str] | None:
    """(kind, target) 또는 None. 제공자가 사내 목록에 없으면(기록이 없어도) 외부로 본다."""
    if is_llm(s):
        p = provider(s)
        if p and p in internal:
            return "internal_llm", p
        return "llm", p or UNKNOWN_PROVIDER
    if is_tool(s) and web.search(tool_name(s)):
        return "search", tool_name(s)
    return None


def summarize(traces: list[Trace], internal_providers: set[str], content_enabled: bool) -> SecuritySummary:
    web = web_search_tools_from_env()
    calls: dict[tuple[str, str], int] = defaultdict(int)
    chars: dict[tuple[str, str], int] = defaultdict(int)
    external = 0
    with_egress = internal_only = 0
    redacted_total = redacted_spans = 0
    redacted_reqs = 0
    stored_preview = False
    for t in traces:
        kinds = set()
        req_redacted = False
        for s in t.spans:
            n = num(s, "app.redacted.count")
            if n and n > 0:
                redacted_total += int(n)
                redacted_spans += 1
                req_redacted = True
            if "app.prompt.preview" in s.attrs:
                stored_preview = True
            c = classify(s, internal_providers, web)
            if c is None:
                continue
            kinds.add(c[0])
            calls[c] += 1
            # 검색 도구는 보낸 것이 도구 인자(검색어)다
            key = "app.tool.args_chars" if c[0] == "search" else "app.request.chars"
            chars[c] += int(num(s, key) or 0)
            if c[0] != "internal_llm":
                external += 1
        redacted_reqs += req_redacted
        if kinds:
            with_egress += 1
            internal_only += kinds == {"internal_llm"}
    egress = [Egress(target=tg, kind=k, calls=n, chars_sent=chars[(k, tg)]) for (k, tg), n in calls.items()]
    egress.sort(key=lambda e: (e.kind == "internal_llm", -e.calls))
    return SecuritySummary(
        external_calls=external,
        internal_only_ratio=round(internal_only / with_egress, 4) if with_egress else 0.0,
        redacted={"total": redacted_total, "spans": redacted_spans, "requests": redacted_reqs},
        content_enabled=content_enabled or stored_preview,
        egress=egress,
    )
