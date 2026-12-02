"""규칙 공통 타입. 규칙 파일은 `check(ctx) -> list[Cause]` 하나만 둔다."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Literal

from pydantic import BaseModel

from tracer.baseline import Attrs, Baseline, Lookup, span_group_values
from tracer.model import MetricPoint, Span, Trace

Severity = Literal["high", "mid", "low"]


class Cause(BaseModel):
    span_id: str
    rule_id: str
    severity: Severity
    message: str
    evidence: dict[str, Any]
    provisional: bool = False  # 진행 중 요청의 결과(끝나면 바뀔 수 있음)
    explain: str = ""  # 처음 보는 사람이 읽을 근거 문장(rules/explain.py). 규칙 이름은 넣지 않는다


@dataclass(frozen=True)
class RuleContext:
    trace: Trace
    baseline: Baseline
    metrics: list[MetricPoint]
    cfg: dict[str, Any]  # 이 규칙의 config.yaml 항목
    route: str | None = None  # 이 trace 의 요청 경로(비교 조건 route)

    def target(self, span: Span) -> Attrs:
        return span_group_values(span, self.route)

    def lookup(self, key: str, span: Span, default_key: str | None = None) -> Lookup:
        return self.baseline.lookup(key, default_key, self.target(span))

    def cause(self, rule_id: str, span_id: str, message: str, **evidence: Any) -> Cause:
        return Cause(span_id=span_id, rule_id=rule_id, severity=self.cfg["severity"], message=message, evidence=evidence)
