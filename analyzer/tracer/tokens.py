"""토큰(요청 한 건 전용). 기간 합계·비용은 다루지 않는다."""

from __future__ import annotations

from collections import defaultdict

from pydantic import BaseModel

from tracer.model import Span, Trace
from tracer.spans import ancestors, is_llm, is_tool, layer, num, text, tool_name


class LayerTokens(BaseModel):
    layer: str  # main | in_tool | subagent
    llm_calls: int
    input: int
    output: int


class ToolTokens(BaseModel):
    tool: str
    llm_calls: int
    input: int
    output: int


class UsualFirstCall(BaseModel):
    median: float | None
    min: int | None
    samples: int


class TraceTokens(BaseModel):
    input: int
    output: int
    cache_read: int
    reasoning: int
    llm_calls: int
    by_layer: list[LayerTokens]
    by_tool: list[ToolTokens]
    first_call_input: int | None  # 첫 메인 LLM 호출의 입력 토큰
    usual_first_call_input: UsualFirstCall | None = None  # 평소 기준의 첫 메인 호출 입력(질문과 무관하게 깔리는 입력 짐작용)


def calls(t: Trace) -> list[Span]:
    """실제로 끝난 LLM 호출만(합성한 진행 중·끊긴 구간 제외)."""
    return [s for s in t.spans if is_llm(s) and not s.in_progress and not s.incomplete]


def _tok(s: Span, key: str) -> int:
    return int(num(s, key) or 0)


def subtree_tokens(t: Trace) -> dict[str, tuple[int, int]]:
    """span → (자기 + 모든 하위 LLM 입력 합, 출력 합). 하위에 LLM 이 없는 span 은 넣지 않는다."""
    out: dict[str, tuple[int, int]] = {}
    ids = {s.span_id for s in t.spans}
    parent = {s.span_id: s.parent_id for s in t.spans}
    for s in calls(t):
        inp, outp = _tok(s, "gen_ai.usage.input_tokens"), _tok(s, "gen_ai.usage.output_tokens")
        cur: str | None = s.span_id
        seen = set()
        while cur is not None and cur in ids and cur not in seen:  # 위로 올라가며 더한다(순환 방지)
            seen.add(cur)
            a, b = out.get(cur, (0, 0))
            out[cur] = (a + inp, b + outp)
            cur = parent.get(cur)
    return out


def call_layer(t: Trace, s: Span) -> str:
    if any(a.name.startswith("subagent ") for a in ancestors(t, s)):
        return "subagent"
    return layer(t, s)


def call_tool(t: Trace, s: Span) -> str | None:
    """도구 안 LLM 을 감싼 가장 가까운 도구(app.llm.parent_tool 이 있으면 그것)."""
    named = text(s, "app.llm.parent_tool")
    if named:
        return named
    return next((tool_name(a) for a in ancestors(t, s) if is_tool(a)), None)


def first_call_input(t: Trace) -> int | None:
    mains = sorted((s for s in calls(t) if call_layer(t, s) == "main"), key=lambda s: s.start_us)
    if not mains or num(mains[0], "gen_ai.usage.input_tokens") is None:
        return None
    return _tok(mains[0], "gen_ai.usage.input_tokens")


def trace_tokens(t: Trace) -> TraceTokens:
    by_layer: dict[str, list[int]] = defaultdict(lambda: [0, 0, 0])
    by_tool: dict[str, list[int]] = defaultdict(lambda: [0, 0, 0])
    tot = [0, 0, 0, 0]
    cs = calls(t)
    for s in cs:
        i, o = _tok(s, "gen_ai.usage.input_tokens"), _tok(s, "gen_ai.usage.output_tokens")
        tot[0] += i
        tot[1] += o
        tot[2] += _tok(s, "gen_ai.usage.cache_read_input_tokens")
        tot[3] += _tok(s, "gen_ai.usage.reasoning_output_tokens")
        lay = call_layer(t, s)
        tool = call_tool(t, s) if lay == "in_tool" or text(s, "app.llm.parent_tool") else None
        for d, k in ((by_layer, lay), (by_tool, tool)):
            if k:
                d[k][0] += 1
                d[k][1] += i
                d[k][2] += o

    def order(rows):
        return sorted(rows, key=lambda r: -(r.input + r.output))

    return TraceTokens(
        input=tot[0], output=tot[1], cache_read=tot[2], reasoning=tot[3], llm_calls=len(cs),
        by_layer=order(LayerTokens(layer=k, llm_calls=v[0], input=v[1], output=v[2]) for k, v in by_layer.items()),
        by_tool=order(ToolTokens(tool=k, llm_calls=v[0], input=v[1], output=v[2]) for k, v in by_tool.items()),
        first_call_input=first_call_input(t),
    )
