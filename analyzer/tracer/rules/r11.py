"""R11 도구가 오류를 결과로 넘김: 도구는 정상으로 끝났는데 (a) 오류를 결과로 바꾼 이벤트(tool.error_swallowed)가 있거나
(b) 그 아래 호출(파일·ES·HTTP 등, LLM 제외)이 오류(ERROR 또는 HTTP 4xx/5xx)로 끝났다."""

from tracer.rules.base import Cause, RuleContext
from tracer.spans import http_failed, is_cancelled, is_llm, is_tool, num, tool_name

RULE_ID = "R11"
_LABEL = {"file.upload": "파일 업로드", "file.download": "파일 내려받기", "es.write": "ES 저장", "es.search": "ES 검색"}


def _status(s) -> int | None:
    v = num(s, "http.response.status_code")
    v = v if v is not None else num(s, "http.status_code")
    return int(v) if v is not None else None


def check(ctx: RuleContext) -> list[Cause]:
    t = ctx.trace
    if is_cancelled(t):
        return []
    out = []
    for tool in filter(is_tool, t.spans):
        if tool.error or str(tool.attrs.get("app.tool.status", "")).lower() == "error":
            continue  # 도구 자체가 실패를 알렸으면 숨긴 것이 아니다(R8 이 본다)
        name = tool_name(tool)
        failed = [s for s in t.descendants(tool.span_id) if not is_llm(s) and not is_tool(s) and http_failed(s)]
        if failed:
            child = min(failed, key=lambda s: s.start_us)
            code = _status(child)
            what = f"HTTP {code}" if code is not None else "오류"
            label = _LABEL.get(child.name, child.name)
            out.append(ctx.cause(RULE_ID, tool.span_id, f"도구가 오류를 결과로 넘김: {name} 안의 {label} 실패({what}) 뒤 정상 결과로 답함",
                                 tool=name, child_span_id=child.span_id, child_name=child.name, status_code=code,
                                 failed_children=len(failed), event=None))
            continue
        swallowed = [e for e in tool.events if e.name == "tool.error_swallowed"]
        if swallowed:
            typ = swallowed[0].attrs.get("exception.type") or "오류"
            out.append(ctx.cause(RULE_ID, tool.span_id, f"도구가 오류를 결과로 넘김: {name} 안의 오류({typ}) 뒤 계속 진행",
                                 tool=name, child_span_id=None, child_name=None, status_code=None,
                                 failed_children=0, event="tool.error_swallowed", events=len(swallowed)))
    return out
