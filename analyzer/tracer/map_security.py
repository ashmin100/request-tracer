"""서비스 지도 노드별 보안 숫자. 위험 등급과 회사 밖 판정은 데이터 보안 화면(security.report)의 계산을 그대로 쓴다."""

from __future__ import annotations

import re
from collections import defaultdict
from typing import TYPE_CHECKING

from pydantic import BaseModel

from tracer.baseline import load_config
from tracer.model import Trace
from tracer.security import _Req, risk_rules, url_read_tools_from_env, web_search_tools_from_env
from tracer.spans import is_user_trace

if TYPE_CHECKING:
    from tracer.service_map import Hop


class NodeSecurity(BaseModel):
    high: int  # 이 노드를 거친 요청 중 위험 높음
    mid: int  # 위험 중간
    requests: int  # 이 노드를 거친 요청(들어온 요청만, 보안 화면과 같은 기준)
    external_calls: int  # 이 노드로 들어간 호출 중 회사 밖으로 나간 것


def node_security(traces: list[Trace], hops_by_trace: dict[str, list[Hop]], internal: set[str],
                  web: re.Pattern[str] | None = None, url: re.Pattern[str] | None = None) -> dict[str, NodeSecurity]:
    rr = risk_rules(load_config().get("security", {}).get("risk_levels", []))
    web, url = web or web_search_tools_from_env(), url or url_read_tools_from_env()
    out: dict[str, dict[str, int]] = defaultdict(lambda: {"high": 0, "mid": 0, "requests": 0, "external_calls": 0})
    for t in traces:
        if not is_user_trace(t):  # 보안 화면(/api/security/report)과 같은 기준
            continue
        req = _Req(t, internal, web, url, rr)
        risk = req.risk
        hs = hops_by_trace.get(t.trace_id, [])
        # 회사 밖 호출은 보안 화면과 같은 목록(req.external)을 쓰고, 각 span 을 위쪽 가장 가까운 경계(hop)의 노드에 붙인다
        node_at = {h.span.span_id: h.target for h in hs}
        by_id = {s.span_id: s for s in t.spans}
        for _, s in req.external:
            p, depth = s, 0
            while p is not None and p.span_id not in node_at and depth < 200:
                p, depth = by_id.get(p.parent_id or ""), depth + 1
            if p is not None and p.span_id in node_at:
                out[node_at[p.span_id]]["external_calls"] += 1
        for n in {h.target for h in hs}:
            out[n]["requests"] += 1
            if risk in ("high", "mid"):
                out[n][risk] += 1
    return {n: NodeSecurity(**v) for n, v in out.items()}
