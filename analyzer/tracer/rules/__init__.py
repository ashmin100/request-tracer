"""원인 규칙 엔진. 규칙 하나 = 파일 하나(`check(ctx) -> list[Cause]`)."""

from __future__ import annotations

import logging

from tracer.baseline import Baseline
from tracer.model import MetricPoint, Trace
from tracer.rules import c1, c2, c3, c4, r1, r2, r3, r4, r5, r6, r7, r8, r9, r10, r11
from tracer.rules.base import Cause, RuleContext
from tracer.rules.explain import explain
from tracer.spans import route_of

log = logging.getLogger(__name__)

RULES = [r1, r2, r3, r4, r5, r6, r7, r8, r9, r10, r11, c1, c2, c3, c4]
_SEVERITY_ORDER = {"high": 0, "mid": 1, "low": 2}

__all__ = ["Cause", "RULES", "run_rules"]


def run_rules(trace: Trace, baseline: Baseline, metrics: list[MetricPoint], strict: bool = False) -> list[Cause]:
    """trace 하나에 규칙 15개를 돌린다. 한 규칙이 실패해도 나머지 결과는 준다(strict 면 그대로 올림)."""
    cfg = baseline.config["rules"]
    causes: list[Cause] = []
    route = route_of(trace)
    for rule in RULES:
        ctx = RuleContext(trace, baseline, metrics, cfg[rule.RULE_ID], route)
        try:
            causes.extend(rule.check(ctx))
        except Exception:
            if strict:
                raise
            log.exception("규칙 %s 실패 (trace %s)", rule.RULE_ID, trace.trace_id)
    # C3(평소보다 느림)는 다른 규칙이 이미 이름 붙인 span 에서는 빼고, 루트 구간에도 붙이지 않는다
    named = {c.span_id for c in causes if c.rule_id != "C3"}
    root = trace.root()
    causes = [c for c in causes if c.rule_id != "C3" or (c.span_id not in named and (not root or c.span_id != root.span_id))]
    causes = [c.model_copy(update={"explain": explain(trace, c)}) for c in causes]
    return sorted(causes, key=lambda c: (_SEVERITY_ORDER[c.severity], c.rule_id))
