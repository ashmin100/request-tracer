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
from tracer.spans import ancestors, fmt_dur, is_cancelled, is_tool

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


class ErrorGroup(BaseModel):
    fingerprint: str
    service: str
    span_name: str
    count: int
    first_us: int
    last_us: int
    buckets: list[int]
    swallowed: bool
    rule_id: str | None
    analysis: str
    chain: list[str]
    trace_ids: list[str]


@dataclass
class _Hit:
    trace: Trace
    span: Span
    ts_us: int
    fp: str


@dataclass
class _Acc:
    hits: list[_Hit] = field(default_factory=list)


def _chain_text(t: Trace, s: Span, fp: str) -> list[str]:
    """오류가 처음 난 span 에서 루트까지. 오류인 구간은 지문을 붙인다."""
    errs = {x.span_id for x in error_chain(t, s)}
    out = [f"{s.name} · {fp}" if fp else s.name]
    for a in ancestors(t, s):
        out.append(f"{a.name} · {fingerprint(a.error_message)}" if a.span_id in errs and a.error_message else a.name)
    return out


def _collect(traces: list[Trace]) -> list[tuple[bool, _Hit]]:
    hits: list[tuple[bool, _Hit]] = []
    for t in traces:
        if is_cancelled(t):  # 사용자가 중단한 요청은 오류로 세지 않는다
            continue
        for s in t.spans:
            if is_blocked_precheck(s):  # 사전 검사의 차단은 정책 결과라 오류로 묶지 않는다
                continue
            # 오류가 처음 난 곳만 센다(오류 자식이 있으면 그 자식에서 센다)
            if s.error and not any(c.error and not is_blocked_precheck(c) for c in t.children(s.span_id)):
                hits.append((False, _Hit(t, s, s.end_us, fingerprint(s.error_message))))
            for e in s.events:
                if e.name == "tool.error_swallowed":
                    msg = e.attrs.get("exception.message")
                    typ = e.attrs.get("exception.type")
                    text = f"{typ}: {msg}" if typ and msg else (msg or typ or e.attrs.get("message") or "")
                    hits.append((True, _Hit(t, s, e.ts_us, fingerprint(str(text)))))
    return hits


def _analysis(g: list[_Hit], swallowed: bool, rule: Cause | None, chain: list[str]) -> str:
    n = len(g)
    reqs = len({h.trace.trace_id for h in g})
    parts = [f"{n}건, 요청 {reqs}개에서 발생했다."]
    if rule is not None:
        parts.append(f"원인 규칙 {rule.rule_id}: {rule.message}.")
    if swallowed:
        parts.append("도구 오류를 예외로 던지지 않고 결과 글로 넘겨 에이전트가 계속 진행했다. 화면에는 오류가 안 보이고 시간만 길어진다.")
    elif len(chain) > 1:
        parts.append(f"오류가 {chain[1].split(' · ')[0]} 쪽으로 이어졌다.")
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
) -> list[ErrorGroup]:
    groups: dict[tuple, list[_Hit]] = defaultdict(list)
    for sw, h in _collect(traces):
        if swallowed is None or swallowed == sw:
            groups[(h.span.service, h.span.name, h.fp, sw)].append(h)
    if not groups:
        return []
    all_ts = [h.ts_us for g in groups.values() for h in g]
    lo = start_us if start_us is not None else min(all_ts)
    hi = end_us if end_us is not None else max(all_ts)
    width = max((hi - lo) / BUCKETS, 1)
    out = []
    for (service, name, fp, sw), g in groups.items():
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
        chain = _chain_text(latest.trace, latest.span, fp)
        out.append(ErrorGroup(
            fingerprint=fp, service=service, span_name=name, count=len(g),
            first_us=g[0].ts_us, last_us=latest.ts_us, buckets=buckets, swallowed=sw, rule_id=rule_id,
            analysis=_analysis(g, sw, rule, chain), chain=chain,
            trace_ids=list(dict.fromkeys(h.trace.trace_id for h in reversed(g)))[:20],
        ))
    return sorted(out, key=lambda e: (-e.count, -e.last_us))
