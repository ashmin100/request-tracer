"""토큰 분석. 요청(trace)·LLM 호출 단위로만 센다(사용자·계정 단위 없음).

비용은 tracer/pricing.yaml 의 단가로 계산한다. 파일이 없거나 비었거나 그 모델의 단가가 없으면 null.
"""

from __future__ import annotations

from collections import defaultdict
from pathlib import Path
from typing import Any

import yaml
from pydantic import BaseModel

from tracer.model import Span, Trace
from tracer.security import provider
from tracer.spans import ancestors, is_llm, is_tool, layer, median, model_of, num, route_of, text, tool_name

PRICING_PATH = Path(__file__).parent / "pricing.yaml"
SERIES_BUCKETS = 24
TOP_N = 20


class Pricing(BaseModel):
    currency: str
    models: dict[str, dict[str, float]]

    def cost(self, model: str, inp: int, out: int) -> float | None:
        p = self.models.get(model)
        if not p:
            return None
        return inp / 1e6 * float(p.get("input_per_mtok", 0)) + out / 1e6 * float(p.get("output_per_mtok", 0))


def load_pricing(path: Path = PRICING_PATH) -> Pricing | None:
    try:
        raw = yaml.safe_load(path.read_text())
    except (OSError, yaml.YAMLError):
        return None
    if not isinstance(raw, dict) or not raw.get("models"):
        return None
    return Pricing(currency=str(raw.get("currency") or ""), models=raw["models"])


class Totals(BaseModel):
    requests: int
    llm_calls: int
    input: int
    output: int
    cache_read: int
    reasoning: int
    avg_input_per_request: float | None
    avg_output_per_request: float | None
    min_input_per_call: int | None
    cost: float | None
    currency: str | None


class Previous(BaseModel):
    input: int
    output: int
    requests: int
    cost: float | None


class SeriesPoint(BaseModel):
    ts_us: int
    input: int
    output: int
    requests: int


class ByModel(BaseModel):
    model: str
    provider: str | None
    internal: bool
    llm_calls: int
    input: int
    output: int
    cost: float | None


class ByLayer(BaseModel):
    layer: str
    llm_calls: int
    input: int
    output: int


class ByTool(BaseModel):
    tool: str
    llm_calls: int
    input: int
    output: int


class ByRoute(BaseModel):
    route: str
    requests: int
    input: int
    output: int


class TopRequest(BaseModel):
    trace_id: str
    started_us: int
    root_name: str
    input: int
    output: int
    llm_calls: int
    cost: float | None


class TopCall(BaseModel):
    trace_id: str
    span_id: str
    name: str
    model: str
    layer: str
    input: int
    output: int
    started_us: int


class FixedInput(BaseModel):
    min_input_per_call: int | None
    median_first_call_input: float | None
    samples: int


class TokenReport(BaseModel):
    totals: Totals
    previous: Previous
    series: list[SeriesPoint]
    by_model: list[ByModel]
    by_layer: list[ByLayer]
    by_tool: list[ByTool]
    by_route: list[ByRoute]
    top_requests: list[TopRequest]
    top_calls: list[TopCall]
    fixed_input_estimate: FixedInput


def _calls(t: Trace, model: str | None = None) -> list[Span]:
    """실제로 끝난 LLM 호출만(합성한 진행 중·끊긴 구간 제외)."""
    return [s for s in t.spans if is_llm(s) and not s.in_progress and not s.incomplete
            and (model is None or model_of(s) == model)]


def _tok(s: Span, key: str) -> int:
    return int(num(s, key) or 0)


def subtree_tokens(t: Trace) -> dict[str, tuple[int, int]]:
    """span → (자기 + 모든 하위 LLM 입력 합, 출력 합). 하위에 LLM 이 없는 span 은 넣지 않는다."""
    out: dict[str, tuple[int, int]] = {}
    ids = {s.span_id for s in t.spans}
    parent = {s.span_id: s.parent_id for s in t.spans}
    for s in _calls(t):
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
    named = text(s, "app.llm.parent_tool")
    if named:
        return named
    return next((tool_name(a) for a in ancestors(t, s) if is_tool(a)), None)


def _cost(pricing: Pricing | None, calls: list[tuple[str, int, int]]) -> float | None:
    """단가가 있는 호출의 비용 합. 하나도 없으면 null."""
    if pricing is None:
        return None
    costs = [c for m, i, o in calls if (c := pricing.cost(m, i, o)) is not None]
    return sum(costs) if costs else None


def token_report(
    traces: list[Trace], prev_traces: list[Trace], start_us: int, end_us: int, internal: set[str],
    pricing: Pricing | None, model: str | None = None,
) -> TokenReport:
    reqs = 0
    tot_in = tot_out = cache = reasoning = n_calls = 0
    call_inputs: list[int] = []
    priced: list[tuple[str, int, int]] = []
    series = [[0, 0, 0] for _ in range(SERIES_BUCKETS)]
    width = max((end_us - start_us) / SERIES_BUCKETS, 1)
    by_model: dict[str, dict[str, Any]] = {}
    by_layer: dict[str, list[int]] = defaultdict(lambda: [0, 0, 0])
    by_tool: dict[str, list[int]] = defaultdict(lambda: [0, 0, 0])
    by_route: dict[str, list[int]] = defaultdict(lambda: [0, 0, 0])
    top_requests: list[TopRequest] = []
    top_calls: list[TopCall] = []
    first_inputs: list[int] = []
    for t in traces:
        calls = _calls(t, model)
        if not calls:
            continue
        reqs += 1
        t_in = t_out = 0
        t_priced: list[tuple[str, int, int]] = []
        for s in calls:
            i, o = _tok(s, "gen_ai.usage.input_tokens"), _tok(s, "gen_ai.usage.output_tokens")
            m = model_of(s)
            lay = call_layer(t, s)
            n_calls += 1
            t_in += i
            t_out += o
            cache += _tok(s, "gen_ai.usage.cache_read_input_tokens")
            reasoning += _tok(s, "gen_ai.usage.reasoning_output_tokens")
            if num(s, "gen_ai.usage.input_tokens") is not None:
                call_inputs.append(i)
            t_priced.append((m, i, o))
            p = provider(s)
            bm = by_model.setdefault(m, {"provider": p, "calls": 0, "input": 0, "output": 0})
            bm["provider"] = bm["provider"] or p
            bm["calls"] += 1
            bm["input"] += i
            bm["output"] += o
            by_layer[lay][0] += 1
            by_layer[lay][1] += i
            by_layer[lay][2] += o
            tool = call_tool(t, s) if lay == "in_tool" or text(s, "app.llm.parent_tool") else None
            if tool:
                by_tool[tool][0] += 1
                by_tool[tool][1] += i
                by_tool[tool][2] += o
            top_calls.append(TopCall(trace_id=t.trace_id, span_id=s.span_id, name=s.name, model=m, layer=lay,
                                     input=i, output=o, started_us=s.start_us))
        tot_in += t_in
        tot_out += t_out
        priced += t_priced
        k = min(max(int((t.start_us - start_us) / width), 0), SERIES_BUCKETS - 1)
        series[k][0] += t_in
        series[k][1] += t_out
        series[k][2] += 1
        route = route_of(t) or "(경로 없음)"
        by_route[route][0] += 1
        by_route[route][1] += t_in
        by_route[route][2] += t_out
        root = t.root()
        top_requests.append(TopRequest(trace_id=t.trace_id, started_us=t.start_us, root_name=root.name if root else "",
                                       input=t_in, output=t_out, llm_calls=len(calls), cost=_cost(pricing, t_priced)))
        mains = sorted((s for s in calls if call_layer(t, s) == "main"), key=lambda s: s.start_us)
        if mains and num(mains[0], "gen_ai.usage.input_tokens") is not None:
            first_inputs.append(_tok(mains[0], "gen_ai.usage.input_tokens"))

    prev_reqs = prev_in = prev_out = 0
    prev_priced: list[tuple[str, int, int]] = []
    for t in prev_traces:
        calls = _calls(t, model)
        if not calls:
            continue
        prev_reqs += 1
        for s in calls:
            i, o = _tok(s, "gen_ai.usage.input_tokens"), _tok(s, "gen_ai.usage.output_tokens")
            prev_in += i
            prev_out += o
            prev_priced.append((model_of(s), i, o))

    def by(d: dict[str, list[int]], cls: type, key: str) -> list:
        rows = [cls(**{key: k, "llm_calls": v[0], "input": v[1], "output": v[2]}) for k, v in d.items()]
        return sorted(rows, key=lambda r: -(r.input + r.output))

    def model_cost(m: str, v: dict[str, Any]) -> float | None:
        return pricing.cost(m, v["input"], v["output"]) if pricing else None

    total_cost = _cost(pricing, priced)
    return TokenReport(
        totals=Totals(
            requests=reqs, llm_calls=n_calls, input=tot_in, output=tot_out, cache_read=cache, reasoning=reasoning,
            avg_input_per_request=round(tot_in / reqs, 1) if reqs else None,
            avg_output_per_request=round(tot_out / reqs, 1) if reqs else None,
            min_input_per_call=min(call_inputs) if call_inputs else None,
            cost=total_cost, currency=pricing.currency if pricing else None,
        ),
        previous=Previous(input=prev_in, output=prev_out, requests=prev_reqs, cost=_cost(pricing, prev_priced)),
        series=[SeriesPoint(ts_us=int(start_us + i * width), input=v[0], output=v[1], requests=v[2])
                for i, v in enumerate(series)],
        by_model=sorted((ByModel(model=m, provider=v["provider"], internal=(v["provider"] or "") in internal,
                                 llm_calls=v["calls"], input=v["input"], output=v["output"], cost=model_cost(m, v))
                         for m, v in by_model.items()), key=lambda r: -(r.input + r.output)),
        by_layer=by(by_layer, ByLayer, "layer"),
        by_tool=by(by_tool, ByTool, "tool"),
        by_route=sorted((ByRoute(route=k, requests=v[0], input=v[1], output=v[2]) for k, v in by_route.items()),
                        key=lambda r: -(r.input + r.output)),
        top_requests=sorted(top_requests, key=lambda r: -(r.input + r.output))[:TOP_N],
        top_calls=sorted(top_calls, key=lambda r: -(r.input + r.output))[:TOP_N],
        fixed_input_estimate=FixedInput(
            min_input_per_call=min(first_inputs) if first_inputs else None,
            median_first_call_input=median(first_inputs) if first_inputs else None, samples=len(first_inputs)),
    )
