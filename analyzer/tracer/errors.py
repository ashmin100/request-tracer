"""오류 묶기. 메시지에서 숫자·경로·따옴표 안 값을 지운 지문(fingerprint)으로 같은 종류를 한 줄로 묶는다.

묶음에는 지문만 남기고 원문 메시지는 남기지 않는다. 이메일·키 모양 값은 지문을 만들기 전에 지운다
(Collector 에서 한 번 지우지만, 저장소를 거치지 않은 메시지도 있으므로 여기서 다시 지운다).
"""

from __future__ import annotations

import re
from collections import Counter, defaultdict
from dataclasses import dataclass, field

from pydantic import BaseModel

from tracer.model import Span, Trace
from tracer.precheck import is_blocked_precheck, prechecks
from tracer.rules import Cause
from tracer.rules.c4 import error_chain
from tracer.spans import (ancestors, display_name, fmt_dur, is_cancelled, is_db, is_es, is_http_client, is_llm, is_parse,
                          is_tool, tool_name)

FINGERPRINT_MAX = 200
BUCKETS = 12

# 이메일 앞부분은 RFC 5322 가 허용하는 기호까지 본다(Collector 보다 넓게)
_EMAIL = re.compile(r"[\w.!#$%&'*+/=?^`{|}~-]+@[\w-]+(?:\.[\w-]+)+")
_KEY = re.compile(
    r"(?i)(?:\b(?:sk|pk|rk|tvly|ghp|gho|ghs|glpat|xox[abpr])[-_][A-Za-z0-9_-]{16,}|\bAKIA[0-9A-Z]{16}\b"
    r"|\bAIza[0-9A-Za-z_-]{35}|\bbearer\s+[A-Za-z0-9._~+/=-]{16,}"
    r"|\b(?:api[_-]?key|secret|password|passwd|token)\s*[=:]\s*[^\s,;&]+|\b[A-Za-z0-9_-]{32,}\b|\[REDACTED\])"
)
_URL = re.compile(r"\b[a-zA-Z][a-zA-Z0-9+.-]*://\S+")
_QUOTED = re.compile(r"'[^']*'|\"[^\"]*\"|`[^`]*`")
_PATH = re.compile(r"(?:[A-Za-z]:)?(?:[\w.~%-]*[\\/])+[\w.~%-]*")
_NUMBER = re.compile(r"\d+(?:[.,:]\d+)*")


def fingerprint(message: str | None) -> str:
    s = message or ""
    s = _EMAIL.sub(" ", s)
    s = _KEY.sub(" ", s)
    s = _URL.sub("<path>", s)
    s = _QUOTED.sub("<val>", s)
    s = _PATH.sub("<path>", s)
    s = _NUMBER.sub("<N>", s)
    s = "".join("<N>" if ch.isdigit() else ch for ch in s)  # \d 가 못 잡는 숫자 문자(위 첨자 등)
    s = re.sub(r"(?:<N>)+", "<N>", s)
    s = re.sub(r"\s+", " ", s).strip()
    return s[:FINGERPRINT_MAX]


class ChainPath(BaseModel):
    count: int
    path: list[str]


class ErrorGroup(BaseModel):
    fingerprint: str
    service: str
    span_name: str
    count: int
    first_us: int
    last_us: int
    buckets: list[int]
    swallowed: bool
    handling: str  # failed: 요청 실패 | swallowed: 결과로 넘김 | cancelled: 사용자가 중단한 요청
    span_kind: str  # tool | llm | es | parse | db | http | other
    tool_name: str | None
    rule_id: str | None
    analysis: str
    chain: list[str]  # 가장 많은 경로
    chains: list[ChainPath]  # 같은 묶음이라도 건마다 경로가 다를 수 있다. 많은 순
    trace_ids: list[str]


@dataclass
class _Hit:
    trace: Trace
    span: Span
    ts_us: int
    fp: str
    handling: str = "failed"
    tool: str | None = None


@dataclass
class _Acc:
    hits: list[_Hit] = field(default_factory=list)


def _chain_name(s: Span) -> str:
    """같은 주소가 보낸 쪽(client)과 받은 쪽(server)에 두 번 나오므로 어느 쪽인지 붙인다."""
    side = {"client": " (보낸 호출)", "server": " (받은 요청)"}.get(s.kind, "")
    return display_name(s) + side


def _chain_text(t: Trace, s: Span, fp: str) -> list[str]:
    """오류가 처음 난 span 에서 루트까지. 오류인 구간은 지문을 붙인다."""
    errs = {x.span_id for x in error_chain(t, s)}
    out = [f"{_chain_name(s)} · {fp}" if fp else _chain_name(s)]
    for a in ancestors(t, s):
        name = _chain_name(a)
        out.append(f"{name} · {fingerprint(a.error_message)}" if a.span_id in errs and a.error_message else name)
    return out


def _span_kind(s: Span) -> str:
    for kind, test in (("llm", is_llm), ("tool", is_tool), ("parse", is_parse), ("es", is_es), ("db", is_db),
                       ("http", is_http_client)):
        if test(s):
            return kind
    return "other"


def _tool_of(t: Trace, s: Span) -> str | None:
    """오류가 난 도구: 그 구간이나 가장 가까운 조상 도구의 이름."""
    return next((tool_name(x) for x in [s, *ancestors(t, s)] if is_tool(x)), None)


def _collect(traces: list[Trace]) -> list[_Hit]:
    """사용자가 중단한 요청은 그 안의 오류와 중단 표시를 모두 cancelled 로 둔다."""
    hits: list[_Hit] = []
    for t in traces:
        cancelled = is_cancelled(t)
        for s in t.spans:
            if is_blocked_precheck(s):  # 사전 검사의 차단은 정책 결과라 오류로 묶지 않는다
                continue
            # 오류가 처음 난 곳만 센다(오류 자식이 있으면 그 자식에서 센다)
            if s.error and not any(c.error and not is_blocked_precheck(c) for c in t.children(s.span_id)):
                hits.append(_Hit(t, s, s.end_us, fingerprint(s.error_message),
                                 "cancelled" if cancelled else "failed", _tool_of(t, s)))
            for e in s.events:
                if e.name == "tool.error_swallowed":
                    msg = e.attrs.get("exception.message")
                    typ = e.attrs.get("exception.type")
                    text = f"{typ}: {msg}" if typ and msg else (msg or typ or e.attrs.get("message") or "")
                    tool = e.attrs.get("gen_ai.tool.name")
                    hits.append(_Hit(t, s, e.ts_us, fingerprint(str(text)), "cancelled" if cancelled else "swallowed",
                                     str(tool) if tool else _tool_of(t, s)))
                elif e.name == "request.cancelled":
                    hits.append(_Hit(t, s, e.ts_us, "request.cancelled", "cancelled", None))
    return hits


def _analysis(g: list[_Hit], handling: str, rule: Cause | None, chains: list[ChainPath]) -> str:
    chain = chains[0].path
    n = len(g)
    reqs = len({h.trace.trace_id for h in g})
    parts = [f"{n}건, 요청 {reqs}개에서 발생했다."]
    if rule is not None:
        parts.append(f"원인 규칙 {rule.rule_id}: {rule.message}.")
    if handling == "cancelled":
        parts.append("사용자가 중단한 요청에서 났다. 요청 실패로 세지 않는다.")
    elif handling == "swallowed":
        parts.append("도구 오류를 예외로 던지지 않고 결과 글로 넘겨 에이전트가 계속 진행했다. 화면에는 오류가 안 보이고 시간만 길어진다.")
    elif len(chains) > 1 and len(chain) == 1:
        parts.append(f"오류가 이어진 경로가 {len(chains)}가지다(가장 많은 경로 {chains[0].count}건).")
    elif len(chains) > 1:
        nxt = chain[1].split(' · ')[0]
        if all(len(c.path) > 1 and c.path[1].split(' · ')[0] == nxt for c in chains):  # 갈리는 곳은 더 위
            parts.append(f"오류가 {nxt} 쪽으로 이어졌다. 경로는 {len(chains)}가지다(가장 많은 경로 {chains[0].count}건).")
        else:
            parts.append(f"오류가 이어진 경로가 {len(chains)}가지다. 가장 많은 {chains[0].count}건은 {nxt} 쪽으로 이어졌다.")
    elif len(chain) > 1:
        parts.append(f"오류가 {chain[1].split(' · ')[0]} 쪽으로 이어졌다.")
    if handling != "failed" and len(chains) > 1:
        parts.append(f"경로가 {len(chains)}가지로 갈린다(가장 많은 경로 {chains[0].count}건).")
    span_s = (max(h.ts_us for h in g) - min(h.ts_us for h in g)) / 1e6
    if n >= 3 and span_s <= 600:
        parts.append(f"{fmt_dur(span_s)} 사이에 몰려 났다.")
    blocked = [p for h in reversed(g) for p in prechecks(h.trace) if p.blocked]
    if blocked:
        p = blocked[0]  # 가장 최근 요청의 것
        parts.append(f"사전 검사에서 차단됨(금지어 {p.block_word_count}개, 개인정보 {p.pii_total}건).")
    tools = Counter(a.name for h in g for a in ancestors(h.trace, h.span) if is_tool(a))
    if tools and not is_tool(g[0].span):
        name, k = tools.most_common(1)[0]
        parts.append(f"{n}건 중 {k}건이 {name} 안에서 났다.")
    return " ".join(parts)


def group_errors(
    traces: list[Trace],
    causes: dict[str, list[Cause]],
    swallowed: bool | None = None,
    start_us: int | None = None,
    end_us: int | None = None,
    cancelled: bool = False,
) -> list[ErrorGroup]:
    """cancelled=False 면 사용자가 중단한 요청은 뺀다(요청 실패로 세지 않는다)."""
    groups: dict[tuple, list[_Hit]] = defaultdict(list)
    for h in _collect(traces):
        if h.handling == "cancelled" and not cancelled:
            continue
        if swallowed is None or swallowed == (h.handling == "swallowed"):
            groups[(h.span.service, h.span.name, h.fp, h.handling)].append(h)
    if not groups:
        return []
    all_ts = [h.ts_us for g in groups.values() for h in g]
    lo = start_us if start_us is not None else min(all_ts)
    hi = end_us if end_us is not None else max(all_ts)
    width = max((hi - lo) / BUCKETS, 1)
    out = []
    for (service, name, fp, handling), g in groups.items():
        g.sort(key=lambda h: h.ts_us)
        buckets = [0] * BUCKETS
        for h in g:
            buckets[min(max(int((h.ts_us - lo) / width), 0), BUCKETS - 1)] += 1
        span_causes = [c for h in g for c in causes.get(h.trace.trace_id, [])
                       if c.span_id == h.span.span_id or c.span_id in {a.span_id for a in ancestors(h.trace, h.span)}]
        # 오류 연쇄(C4)·평소보다 느림(C3)은 일반 규칙이라, 구체적인 원인 규칙이 있으면 그것을 대표로
        specific = [c for c in span_causes if c.rule_id not in ("C3", "C4")] or span_causes
        rule_id = Counter(c.rule_id for c in specific).most_common(1)[0][0] if specific else None
        rule = next((c for c in reversed(span_causes) if c.rule_id == rule_id), None)
        latest = g[-1]
        # 많은 순, 같으면 최근 순(g 는 시각 순이라 뒤에서부터 센다)
        paths = Counter(tuple(_chain_text(h.trace, h.span, fp)) for h in reversed(g))
        chains = [ChainPath(count=n, path=list(p)) for p, n in paths.most_common()]
        chain = chains[0].path
        out.append(ErrorGroup(
            fingerprint=fp, service=service, span_name=name, count=len(g),
            first_us=g[0].ts_us, last_us=latest.ts_us, buckets=buckets, swallowed=handling == "swallowed",
            handling=handling, span_kind="tool" if handling == "swallowed" else _span_kind(latest.span),
            tool_name=latest.tool, rule_id=rule_id, analysis=_analysis(g, handling, rule, chains), chain=chain, chains=chains,
            trace_ids=list(dict.fromkeys(h.trace.trace_id for h in reversed(g)))[:20],
        ))
    return sorted(out, key=lambda e: (-e.count, -e.last_us))
