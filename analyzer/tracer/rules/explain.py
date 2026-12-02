"""원인 근거 문장(explain). 처음 보는 사람이 읽는 한국어 한두 문장을 규칙별로 evidence 값에서 만든다.

규칙 이름은 화면이 따로 보이므로 문장에 넣지 않는다. 내부 id·속성 키·span id·주소도 넣지 않는다.
근거 값이 모자라면 빈 문자열을 돌려준다(화면은 message 만 보인다).
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from tracer.model import Trace
from tracer.rules.base import Cause
from tracer.spans import fmt_chars, fmt_dur, step_label, tool_label

MB = 1024 * 1024
_SQL_OP = {"SELECT": "조회", "INSERT": "저장", "UPDATE": "저장", "MERGE": "저장", "DELETE": "삭제"}


def _label(t: Trace, span_id: str | None, fallback: str | None = None) -> str | None:
    s = t.span(span_id)
    return step_label(s) if s is not None else fallback


def _r1(t: Trace, e: dict[str, Any], c: Cause) -> str:
    tps, base = e["tokens_per_sec"], e["baseline_tps"]
    return (f"1초에 {tps:.0f}토큰씩 글을 썼습니다. 같은 모델의 평소 속도(1초에 {base:.0f}토큰)의 {tps / base:.0%}입니다."
            f" 답 길이는 {e['output_tokens']:.0f}토큰입니다.")


def _r2(t: Trace, e: dict[str, Any], c: Cause) -> str:
    return (f"{tool_label(e['tool'])} 도구가 AI 모델의 답을 받은 뒤 결과를 돌려주기까지 {fmt_dur(e['gap_s'])}가 비었습니다."
            f" 그사이 검색 저장소에 기록을 저장하느라 {fmt_dur(e['es_write_s'])}를 썼습니다.")


def _r3(t: Trace, e: dict[str, Any], c: Cause) -> str:
    who = f"앞선 요청 {e['waiting']:.0f}건이 끝나기를" if e.get("waiting", 0) > 0 else "차례를"
    return (f"AI 모델 서버에서 {who} 기다리느라 첫 글자가 나오기까지 {fmt_dur(e['ttft_ms'] / 1000)}가 걸렸습니다."
            f" 질문 길이로 보면 {fmt_dur(e['expected_ms'] / 1000)} 안에 나와야 합니다.")


def _r4(t: Trace, e: dict[str, Any], c: Cause) -> str:
    what = f"{e['mb']:.1f}MB {e['ext']}" if e.get("mb") else e["ext"]
    out = f"{what} 파일 내용을 읽는 데 {fmt_dur(e['seconds'])}가 걸렸습니다."
    per, base = e.get("s_per_mb"), e.get("baseline_s_per_mb")
    if per and base:
        out += f" 1MB당 {per:.2f}초로, 평소({base:.2f}초)의 {per / base:.1f}배입니다."
    return out


def _r5(t: Trace, e: dict[str, Any], c: Cause) -> str:
    return f"답을 다 만든 뒤 내보내도 되는지 확인하느라 {fmt_dur(e['hold_s'])} 동안 사용자 화면에 아무것도 보내지 않았습니다."


def _r6(t: Trace, e: dict[str, Any], c: Cause) -> str:
    return f"답의 근거를 확인하는 단계가 만든 답을 {e['retries']}번 버리고 다시 만들게 해서 {fmt_dur(e['extra_s'])}가 더 걸렸습니다."


def _r7(t: Trace, e: dict[str, Any], c: Cause) -> str:
    out = f"AI 모델이 {fmt_dur(e['seconds'])} 동안 첫 글자도 보내지 않아 시간 초과로 끝났습니다."
    if e.get("images"):
        big = f"(가장 큰 것 {e['image_max_bytes'] / MB:.0f}MB)" if e.get("image_max_bytes") else ""
        out += f" 질문에 이미지 {e['images']:.0f}장{big}이 들어 있었습니다."
    return out


def _r8(t: Trace, e: dict[str, Any], c: Cause) -> str:
    per = ", ".join(f"{tool_label(name)} {n}번" for name, n in sorted(e["tools"].items(), key=lambda x: -x[1]))
    return (f"도구가 {e['failures']}번 실패했습니다({per}). 실패한 호출에 {fmt_dur(e['seconds'])},"
            f" 요청 전체 시간의 {e['ratio']:.0%}를 썼습니다.")


def _r9(t: Trace, e: dict[str, Any], c: Cause) -> str:
    if e["tool_output_chars"] > 0:
        return (f"바로 앞 도구 {e['tool_calls']}개가 돌려준 글이 {fmt_chars(e['tool_output_chars'])}에 달해,"
                " AI 모델이 한 번에 읽을 수 있는 양을 넘었습니다.")
    return "AI 모델에 넣은 글이 한 번에 읽을 수 있는 양을 넘었습니다."


def _r10(t: Trace, e: dict[str, Any], c: Cause) -> str:
    return (f"AI 작업 준비(도구·스킬 불러오기)에 {fmt_dur(e['ms'] / 1000)}가 걸렸습니다."
            f" 평소에는 {fmt_dur(e['baseline_ms'] / 1000)}입니다.")


def _r11(t: Trace, e: dict[str, Any], c: Cause) -> str:
    tool = tool_label(e["tool"])
    if e.get("event"):
        return (f"{tool} 도구 안에서 오류가 났지만 실패로 알리지 않고 오류 내용을 결과 글로 돌려줘,"
                " AI가 그대로 다음 단계를 이어 갔습니다.")
    child = _label(t, e.get("child_span_id"), e.get("child_name"))
    code = f"(응답 코드 {e['status_code']})" if e.get("status_code") is not None else ""
    return f"{tool} 도구 안에서 「{child}」 단계가 실패했는데{code}, 도구는 실패를 알리지 않고 정상 결과처럼 돌려줬습니다."


def _c1(t: Trace, e: dict[str, Any], c: Cause) -> str:
    op = _SQL_OP.get(str(e.get("operation") or "").upper(), "작업")
    out = f"데이터베이스 {op} 한 번에 {fmt_dur(e['ms'] / 1000)}가 걸렸습니다."
    if e.get("baseline_source") == "data" and e.get("baseline_ms"):
        out += f" 평소에는 {fmt_dur(e['baseline_ms'] / 1000)}입니다."
    return out


def _c2(t: Trace, e: dict[str, Any], c: Cause) -> str:
    out = f"{e['target']}의 응답을 {fmt_dur(e['ms'] / 1000)} 기다렸습니다."
    parent = _label(t, e.get("parent_span_id"))
    if parent:
        out += f" 이 시간이 「{parent}」 단계 시간의 {e['ratio']:.0%}입니다."
    return out


def _c3(t: Trace, e: dict[str, Any], c: Cause) -> str:
    return (f"「{_label(t, c.span_id)}」 단계가 {fmt_dur(e['ms'] / 1000)} 걸렸습니다."
            f" 같은 단계의 평소 시간({fmt_dur(e['baseline_ms'] / 1000)})의 {e['times']:.1f}배입니다.")


def _c4(t: Trace, e: dict[str, Any], c: Cause) -> str:
    chain, names = e["chain"], e["names"]
    first, top = _label(t, chain[0], names[0]), _label(t, chain[-1], names[-1])
    return f"「{first}」 단계에서 난 오류가 위 단계 {len(chain) - 1}곳(「{top}」까지)으로 이어져 요청이 실패했습니다."


TEMPLATES: dict[str, Callable[[Trace, dict[str, Any], Cause], str]] = {
    "R1": _r1, "R2": _r2, "R3": _r3, "R4": _r4, "R5": _r5, "R6": _r6, "R7": _r7, "R8": _r8, "R9": _r9,
    "R10": _r10, "R11": _r11, "C1": _c1, "C2": _c2, "C3": _c3, "C4": _c4,
}


def explain(t: Trace, c: Cause) -> str:
    fn = TEMPLATES.get(c.rule_id)
    if fn is None:
        return ""
    try:
        return fn(t, c.evidence, c)
    except (KeyError, TypeError, ValueError, ZeroDivisionError, IndexError, AttributeError):
        return ""
