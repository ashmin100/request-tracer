"""데이터 보안 집계. 요청(trace) 단위로만 센다. 사용자·계정 단위 집계는 만들지 않는다."""

from __future__ import annotations

import os
import re
from collections import defaultdict
from typing import Literal

from pydantic import BaseModel

from tracer.baseline import load_config
from tracer.io import INPUT_KEYS, OUTPUT_KEYS
from tracer.model import Span, Trace
from tracer.precheck import PrecheckSummary, prechecks
from tracer.precheck import summarize as summarize_prechecks
from tracer.spans import is_llm, is_tool, median, num, route_of, text, tool_name

UNKNOWN_PROVIDER = "(제공자 미기록)"


class Egress(BaseModel):
    target: str
    kind: Literal["llm", "search", "url", "internal_llm"]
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


def url_read_tools_from_env() -> re.Pattern[str]:
    raw = os.getenv("URL_READ_TOOLS", "fetch_url,read_url,load_url,web_fetch,url_reader,browse_url")
    return re.compile("|".join(re.escape(x.strip()) for x in raw.split(",") if x.strip()), re.I)


def provider(s: Span) -> str | None:
    p = text(s, "gen_ai.provider.name") or text(s, "gen_ai.system")
    return p.lower() if p else None


def classify(s: Span, internal: set[str], web: re.Pattern[str],
             url: re.Pattern[str] | None = None) -> tuple[str, str] | None:
    """(kind, target) 또는 None. 제공자가 사내 목록에 없으면(기록이 없어도) 외부로 본다."""
    if is_llm(s):
        p = provider(s)
        if p and p in internal:
            return "internal_llm", p
        return "llm", p or UNKNOWN_PROVIDER
    if is_tool(s) and web.search(tool_name(s)):
        return "search", tool_name(s)
    if is_tool(s) and (url or url_read_tools_from_env()).search(tool_name(s)):
        return "url", tool_name(s)
    return None


def sent_chars(s: Span, kind: str) -> int:
    """보낸 글자 수. 도구는 보낸 것이 도구 인자(검색어·주소)다."""
    return int(num(s, "app.request.chars" if kind in ("llm", "internal_llm") else "app.tool.args_chars") or 0)


def has_content(s: Span) -> bool:
    """입력·출력 원문(또는 프롬프트 미리보기)이 기록에 남아 있다."""
    return any(s.attrs.get(k) not in (None, "") for k in (*INPUT_KEYS, *OUTPUT_KEYS, "app.prompt.preview"))


def summarize(traces: list[Trace], internal_providers: set[str], content_enabled: bool) -> SecuritySummary:
    web, url = web_search_tools_from_env(), url_read_tools_from_env()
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
            stored_preview = stored_preview or has_content(s)
            c = classify(s, internal_providers, web, url)
            if c is None:
                continue
            kinds.add(c[0])
            calls[c] += 1
            chars[c] += sent_chars(s, c[0])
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


# ── 데이터 보안 화면(/api/security/report) ─────────────────────────────
# 전부 저장된 추적 기록을 읽어 사후 계산한다. 요청 경로에는 아무것도 더하지 않는다.
# 민감 값은 종류·건수만 다루고 값 자체는 읽지 않는다(가린 자리 "[REDACTED]" 의 위치만 센다).

MASK = "[REDACTED]"
ERASED = "erased"
ERASED_LABEL = "기록에서 가린 민감한 값"
RISK_LABEL = {"high": "높음", "mid": "중간", "low": "낮음"}
_RISK_ORDER = {"high": 0, "mid": 1, "low": 2}
EXTERNAL_LABEL = {"llm": "외부 AI 모델", "search": "웹 검색", "url": "웹 페이지 읽기"}
# 사전 검사가 남기는 개인정보 종류 이름(대소문자 무시) → 화면 이름. 없는 이름은 그대로 보인다
PII_LABEL = {"email": "이메일 주소", "phone": "전화번호", "mobile_phone": "휴대전화 번호", "tel": "전화번호",
             "rrn": "주민등록번호", "resident_number": "주민등록번호", "card": "카드 번호", "credit_card": "카드 번호",
             "account": "계좌 번호", "bank_account": "계좌 번호", "passport": "여권 번호", "api_key": "API 키"}
_COND_TEXT = {
    "external": {True: "요청 내용 일부가 회사 밖(외부 AI 모델·웹 검색·웹 페이지 읽기)으로 나감",
                 False: "회사 밖으로 나간 내용이 없음(회사 안 AI 모델만 썼거나 AI 를 쓰지 않음)"},
    "sensitive": {True: "개인정보나 비밀번호 같은 민감한 값이 들어 있었음", False: "민감한 값은 발견되지 않음"},
}


def pii_label(kind: str) -> str:
    return PII_LABEL.get(kind.lower(), kind)


class RiskRule(BaseModel):
    level: str
    label: str
    text: str
    external: bool | None
    sensitive: bool | None


def risk_rules(raw: list[dict]) -> list[RiskRule]:
    """설정의 등급 줄 → 화면 문장. 문장은 조건에서 만들어 계산과 어긋나지 않는다."""
    rules = []
    for r in raw:
        conds = {k: r.get(k) for k in ("external", "sensitive")}
        parts = [_COND_TEXT[k][v] for k, v in conds.items() if v is not None]
        rules.append(RiskRule(level=r["level"], label=RISK_LABEL[r["level"]], text=", 그리고 ".join(parts) or "모든 요청",
                              **conds))
    covered = all(any(_matches(x, e, s) for x in rules) for e in (True, False) for s in (True, False))
    if not covered:
        rules.append(RiskRule(level="low", label=RISK_LABEL["low"], text="위 조건에 맞지 않는 나머지 요청",
                              external=None, sensitive=None))
    return rules


def _matches(r: RiskRule, external: bool, sensitive: bool) -> bool:
    return (r.external is None or r.external == external) and (r.sensitive is None or r.sensitive == sensitive)


def risk_of(rules: list[RiskRule], external: bool, sensitive: bool) -> str:
    return next((r.level for r in rules if _matches(r, external, sensitive)), "low")


class RequestRow(BaseModel):
    trace_id: str
    started_us: int
    route: str | None
    service: str
    external_calls: int
    external_chars: int
    external_targets: list[str]
    prechecked: bool
    precheck_hit: bool
    blocked: bool
    sensitive: dict[str, int]  # 화면 이름 → 건수
    sensitive_total: int
    risk: str
    reason: str


class FunnelStep(BaseModel):
    key: str
    count: int


class RouteCount(BaseModel):
    route: str
    requests: int


class Unchecked(BaseModel):
    external_requests: int
    prechecked: int
    ratio: float | None
    by_route: list[RouteCount]


class TrendSeries(BaseModel):
    group: Literal["external", "blocked", "sensitive"]
    key: str
    label: str
    values: list[int]
    total: int
    prev_total: int


class Trend(BaseModel):
    step_s: int
    starts: list[int]
    series: list[TrendSeries]


class IoSplit(BaseModel):
    input: int  # 모델·도구에 넣은 글(gen_ai.input.messages, gen_ai.tool.call.arguments 등)에서 지운 값
    output: int  # 모델·도구가 돌려준 글(gen_ai.output.messages, gen_ai.tool.call.result 등)에서 지운 값
    other: int  # 그 밖의 속성(SQL 문·주소·오류 문구 등)에서 지운 값
    unknown: int  # 지운 개수만 있고 자리는 기록에 없음(원문 저장이 꺼져 있으면 대부분 여기)
    precheck: int  # 사전 검사가 보내기 전 글에서 찾은 개인정보


class WebSearch(BaseModel):
    calls: int
    query_chars_total: int
    query_chars_median: float | None
    sensitive_calls: int  # 검색 구간 기록(검색어·결과)에서 저장 전에 지운 값이 있던 검색
    sensitive_query_calls: int  # 그중 검색어 자리에서 지운 것(원문 저장이 켜져 있을 때만 셀 수 있다)


class ToolRow(BaseModel):
    kind: str
    target: str
    calls: int
    chars_sent: int
    chars_median: float | None
    chars_max: int | None
    erased: int  # 이 호출 기록에서 저장 전에 지운 값
    sensitive_calls: int  # 민감 값이 확인된 요청 안에서 한 호출


class PrevSummary(BaseModel):
    requests: int
    external_calls: int
    high: int
    sensitive: int


class SecurityReport(BaseModel):
    from_us: int
    to_us: int
    prev_from_us: int
    scanned: int
    definitions: dict[str, str]
    risk_rules: list[RiskRule]
    requests: list[RequestRow]
    funnel: list[FunnelStep]
    unchecked: Unchecked
    trend: Trend
    io: IoSplit
    web_search: WebSearch
    tools: list[ToolRow]
    top: list[str]
    prev: PrevSummary
    services: list[str] = []
    limited: bool = False
    egress: SecuritySummary | None = None
    precheck: PrecheckSummary | None = None


class _Req:
    """요청 하나를 한 번만 훑어 둔다."""

    def __init__(self, t: Trace, internal: set[str], web: re.Pattern[str], url: re.Pattern[str],
                 rules: list[RiskRule]) -> None:
        self.t = t
        self.calls = [(c, s) for s in t.spans if (c := classify(s, internal, web, url)) is not None]
        self.external = [(c, s) for c, s in self.calls if c[0] != "internal_llm"]
        self.checks = prechecks(t)
        self.erased = sum(int(n) for s in t.spans if (n := num(s, "app.redacted.count")) and n > 0)
        self.pii: dict[str, int] = defaultdict(int)
        for p in self.checks:
            for k, n in p.pii.items():
                self.pii[k] += n
        self.sensitive_total = self.erased + sum(self.pii.values())
        self.risk = risk_of(rules, bool(self.external), self.sensitive_total > 0)

    def sensitive(self) -> dict[str, int]:
        out = {ERASED_LABEL: self.erased} if self.erased else {}
        for k, n in sorted(self.pii.items(), key=lambda x: -x[1]):
            if n:
                out[pii_label(k)] = out.get(pii_label(k), 0) + n
        return out

    def row(self) -> RequestRow:
        sens = self.sensitive()
        ext = f"회사 밖 호출 {len(self.external)}건" if self.external else "회사 밖 호출 없음"
        sens_txt = " + ".join(f"{k} {n}건" for k, n in sens.items()) or "민감한 값 없음"
        root = self.t.root()
        return RequestRow(
            trace_id=self.t.trace_id, started_us=self.t.start_us, route=route_of(self.t),
            service=root.service if root else "", external_calls=len(self.external),
            external_chars=sum(sent_chars(s, c[0]) for c, s in self.external),
            external_targets=list(dict.fromkeys(f"{EXTERNAL_LABEL[c[0]]} · {c[1]}" for c, _ in self.external)),
            prechecked=bool(self.checks), precheck_hit=any(p.hits for p in self.checks),
            blocked=any(p.blocked for p in self.checks), sensitive=sens, sensitive_total=self.sensitive_total,
            risk=self.risk, reason=f"{ext}{' + ' if self.external and sens else ' · '}{sens_txt}",
        )


def _locate(s: Span) -> tuple[int, int, int, int]:
    """이 span 에서 지운 값(app.redacted.count)이 어느 자리에 있었나: (넣은 글, 돌려준 글, 그 밖, 자리 모름)."""
    count = int(num(s, "app.redacted.count") or 0)
    if count <= 0:
        return 0, 0, 0, 0
    found = [0, 0, 0]
    for k, v in s.attrs.items():
        if isinstance(v, str) and MASK in v:
            found[0 if k in INPUT_KEYS else 1 if k in OUTPUT_KEYS else 2] += v.count(MASK)
    found[2] += sum(v.count(MASK) for e in s.events for v in e.attrs.values() if isinstance(v, str))
    found[2] += (s.error_message or "").count(MASK)
    left, out = count, []
    for n in found:  # 원래 값에 같은 표시가 있었더라도 Collector 가 센 개수를 넘기지 않는다
        out.append(min(n, left))
        left -= out[-1]
    return out[0], out[1], out[2], left


def _step_s(length_us: int) -> int:
    hours = length_us / 3_600_000_000
    return 300 if hours <= 2 else 3600 if hours <= 48 else 86400


def _median(xs: list[int]) -> float | None:
    return median([float(x) for x in xs]) if xs else None


def report(traces: list[Trace], from_us: int, to_us: int, internal_providers: set[str], content_enabled: bool,
           rules: list[dict] | None = None) -> SecurityReport:
    """traces: 들어온 요청이 있는 추적(이번 기간 + 직전 같은 길이 기간). 시작 시각으로 나눈다."""
    length = to_us - from_us
    prev_from = from_us - length
    rr = risk_rules(rules if rules is not None else load_config().get("security", {}).get("risk_levels", []))
    web, url = web_search_tools_from_env(), url_read_tools_from_env()
    cur_t = [t for t in traces if from_us <= t.start_us < to_us]
    prev_t = [t for t in traces if prev_from <= t.start_us < from_us]
    cur = [_Req(t, internal_providers, web, url, rr) for t in cur_t]
    prev = [_Req(t, internal_providers, web, url, rr) for t in prev_t]

    rows = sorted((q.row() for q in cur), key=lambda r: (_RISK_ORDER[r.risk], -r.started_us))
    funnel = [FunnelStep(key="all", count=len(rows)),
              FunnelStep(key="hit", count=sum(r.precheck_hit for r in rows)),
              FunnelStep(key="blocked", count=sum(r.blocked for r in rows)),
              FunnelStep(key="external", count=sum(r.external_calls > 0 for r in rows)),
              FunnelStep(key="external_sensitive", count=sum(r.external_calls > 0 and r.sensitive_total > 0 for r in rows))]

    ext_rows = [r for r in rows if r.external_calls]
    routes: dict[str, int] = defaultdict(int)
    for r in ext_rows:
        if not r.prechecked:
            routes[r.route or "(경로 미기록)"] += 1
    checked = sum(r.prechecked for r in ext_rows)
    unchecked = Unchecked(external_requests=len(ext_rows), prechecked=checked,
                          ratio=round(checked / len(ext_rows), 4) if ext_rows else None,
                          by_route=[RouteCount(route=k, requests=n) for k, n in sorted(routes.items(), key=lambda x: (-x[1], x[0]))])

    step = _step_s(length)
    starts = list(range(from_us, to_us, step * 1_000_000))

    def counts(reqs: list[_Req]) -> dict[tuple[str, str], list[tuple[int, int]]]:
        out: dict[tuple[str, str], list[tuple[int, int]]] = defaultdict(list)
        for q in reqs:
            ts = q.t.start_us
            for c, _ in q.external:
                out[("external", c[0])].append((ts, 1))
            if any(p.blocked for p in q.checks):
                out[("blocked", "blocked")].append((ts, 1))
            if q.erased:
                out[("sensitive", ERASED)].append((ts, q.erased))
            for k, n in q.pii.items():
                if n:
                    out[("sensitive", k)].append((ts, n))
        return out

    now_c, prev_c = counts(cur), counts(prev)
    order = {"external": 0, "blocked": 1, "sensitive": 2}
    series = []
    for key in sorted(set(now_c) | set(prev_c), key=lambda k: (order[k[0]], k[1] != ERASED, k[1])):
        vals = [0] * len(starts)
        for ts, n in now_c.get(key, []):
            i = (ts - from_us) // (step * 1_000_000)
            if 0 <= i < len(vals):
                vals[i] += n
        g, k = key
        label = (EXTERNAL_LABEL[k] + " 호출" if g == "external" else "보내기 전 검사에서 막힌 요청" if g == "blocked"
                 else ERASED_LABEL if k == ERASED else pii_label(k))
        series.append(TrendSeries(group=g, key=k, label=label, values=vals, total=sum(n for _, n in now_c.get(key, [])),
                                  prev_total=sum(n for _, n in prev_c.get(key, []))))

    loc = [0, 0, 0, 0]
    for q in cur:
        for s in q.t.spans:
            for i, n in enumerate(_locate(s)):
                loc[i] += n
    io = IoSplit(input=loc[0], output=loc[1], other=loc[2], unknown=loc[3],
                 precheck=sum(sum(q.pii.values()) for q in cur))

    searches = [s for q in cur for c, s in q.external if c[0] == "search"]
    qchars = [sent_chars(s, "search") for s in searches]
    web_search = WebSearch(
        calls=len(searches), query_chars_total=sum(qchars), query_chars_median=_median(qchars),
        sensitive_calls=sum((num(s, "app.redacted.count") or 0) > 0 for s in searches),
        sensitive_query_calls=sum(MASK in str(s.attrs.get("gen_ai.tool.call.arguments") or "") for s in searches))

    groups: dict[tuple[str, str], list[tuple[Span, bool]]] = defaultdict(list)
    for q in cur:
        for c, s in q.calls:
            groups[c].append((s, q.sensitive_total > 0))
    tools = []
    for (kind, target), items in groups.items():
        chars = [sent_chars(s, kind) for s, _ in items]
        tools.append(ToolRow(kind=kind, target=target, calls=len(items), chars_sent=sum(chars),
                             chars_median=_median(chars), chars_max=max(chars) if chars else None,
                             erased=sum(int(num(s, "app.redacted.count") or 0) for s, _ in items),
                             sensitive_calls=sum(sens for _, sens in items)))
    tools.sort(key=lambda x: (x.kind == "internal_llm", -x.calls, x.target))

    top = [r.trace_id for r in sorted(ext_rows, key=lambda r: (-r.external_chars, -r.started_us))[:10]]
    prev_sum = PrevSummary(requests=len(prev), external_calls=sum(len(q.external) for q in prev),
                           high=sum(q.risk == "high" for q in prev), sensitive=sum(q.sensitive_total for q in prev))
    # 화면에 그대로 보이는 문장이라 속성 이름·내부 용어 없이 쓴다
    definitions = {
        "external": "회사 밖 호출: 회사 안 AI 모델이 아닌 외부 AI 모델에 보낸 요청, 웹 검색, 웹 페이지 읽기를 셉니다. "
                    "어느 AI 모델인지 기록이 없으면 회사 밖으로 봅니다.",
        "sensitive": "민감한 값: 이메일 주소·전화번호·주민등록번호·비밀번호·인증 키처럼 보이는 값입니다. 기록을 저장하기 전에 "
                     "자동으로 가린 값과, 보내기 전 검사에서 찾은 개인정보를 셉니다. 값 자체는 남기지 않고 개수만 셉니다.",
    }
    return SecurityReport(
        from_us=from_us, to_us=to_us, prev_from_us=prev_from, scanned=len(cur_t), definitions=definitions,
        risk_rules=rr, requests=rows, funnel=funnel, unchecked=unchecked,
        trend=Trend(step_s=step, starts=starts, series=series), io=io, web_search=web_search, tools=tools, top=top,
        prev=prev_sum, egress=summarize(cur_t, internal_providers, content_enabled),
        precheck=summarize_prechecks(cur_t),
    )
