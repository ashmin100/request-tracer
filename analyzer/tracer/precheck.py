"""금지어·개인정보 사전 검사(content.precheck span) 결과. 집계는 검사 단위로만 한다(사용자·계정 단위 없음)."""

from __future__ import annotations

from collections import Counter

from pydantic import BaseModel

from tracer.model import Span, Trace
from tracer.spans import num, text

NAME = "content.precheck"
_PII_PREFIX = "app.precheck.pii."


class Precheck(BaseModel):
    span_id: str
    source: str | None
    blocked: bool
    block_words: list[str]
    block_word_count: int
    pii: dict[str, int]
    pii_total: int
    text_chars: int | None

    @property
    def hits(self) -> int:
        return self.block_word_count + self.pii_total


class WordCount(BaseModel):
    word: str
    count: int


class PiiCount(BaseModel):
    type: str
    count: int


class SourceCount(BaseModel):
    source: str
    checks: int
    blocked: int


class PrecheckSummary(BaseModel):
    checks: int
    blocked: int
    with_hits: int
    block_words: list[WordCount]
    pii: list[PiiCount]
    by_source: list[SourceCount]


def is_precheck(s: Span) -> bool:
    return s.name == NAME


def _blocked(s: Span) -> bool:
    v = s.attrs.get("app.precheck.blocked")
    return v is True or str(v).lower() == "true"


def is_blocked_precheck(s: Span) -> bool:
    return is_precheck(s) and _blocked(s)


def precheck_of(s: Span) -> Precheck:
    raw_words = s.attrs.get("app.precheck.block_words")
    words = [str(w) for w in raw_words] if isinstance(raw_words, list) else []
    pii = {k.removeprefix(_PII_PREFIX): int(v) for k in s.attrs
           if k.startswith(_PII_PREFIX) and (v := num(s, k)) is not None}
    count = num(s, "app.precheck.block_word_count")
    total = num(s, "app.precheck.pii_total")
    chars = num(s, "app.precheck.text_chars")
    return Precheck(
        span_id=s.span_id, source=text(s, "app.precheck.source"), blocked=_blocked(s), block_words=words,
        block_word_count=int(count) if count is not None else len(words), pii=pii,
        pii_total=int(total) if total is not None else sum(pii.values()),
        text_chars=int(chars) if chars is not None else None,
    )


def prechecks(t: Trace) -> list[Precheck]:
    return [precheck_of(s) for s in sorted(t.spans, key=lambda s: s.start_us) if is_precheck(s)]


def summarize(traces: list[Trace]) -> PrecheckSummary:
    checks = [p for t in traces for p in prechecks(t)]
    words: Counter[str] = Counter()
    pii: Counter[str] = Counter()
    by_source: dict[str, list[int]] = {}
    for p in checks:
        words.update(set(p.block_words))  # 한 검사에서 같은 단어는 한 번
        pii.update(p.pii)
        src = by_source.setdefault(p.source or "(미기록)", [0, 0])
        src[0] += 1
        src[1] += p.blocked
    return PrecheckSummary(
        checks=len(checks), blocked=sum(p.blocked for p in checks), with_hits=sum(p.hits > 0 for p in checks),
        block_words=[WordCount(word=w, count=n) for w, n in sorted(words.items(), key=lambda x: (-x[1], x[0]))],
        pii=[PiiCount(type=k, count=n) for k, n in sorted(pii.items(), key=lambda x: (-x[1], x[0]))],
        by_source=[SourceCount(source=s, checks=v[0], blocked=v[1])
                   for s, v in sorted(by_source.items(), key=lambda x: (-x[1][0], x[0]))],
    )
