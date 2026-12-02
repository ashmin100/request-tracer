"""원인 근거 문장(explain): 처음 보는 사람이 읽을 한국어. 규칙 이름·내부 id·속성 키·주소를 넣지 않는다."""

import re

import pytest

from tests.factory import base_spans, sp, tr
from tests.rules.conftest import only
from tracer.baseline import Baseline
from tracer.rules import RULES, Cause, run_rules
from tracer.rules.explain import explain

T = tr(*base_spans(30),
       sp("execute_tool pandas_ai", 1, 5, id="tool", parent="run"),
       sp("file.upload", 2, 3, id="up", parent="tool", kind="client"),
       sp("POST /api/chat/chattitle-generate", 6, 7, id="title", kind="server"),
       sp("chat.prepare", 0.1, 1.2, id="prep", parent="root"),
       sp("SELECT demo.accounts", 0.2, 1.2, id="db", parent="prep"))


def c(rule, span_id="run", **ev):
    return Cause(span_id=span_id, rule_id=rule, severity="high", message="m", evidence=ev)


CASES = [
    (c("R1", tokens_per_sec=45.6, baseline_tps=94.6, output_tokens=81, model="vllm-qwen"),
     "1초에 46토큰씩 글을 썼습니다. 같은 모델의 평소 속도(1초에 95토큰)의 48%입니다. 답 길이는 81토큰입니다."),
    (c("R2", tool_span_id="tool", tool="pandas_ai", gap_s=3.2, es_write_s=2.9, es_target="usage"),
     "표 계산(스프레드시트) 도구가 AI 모델의 답을 받은 뒤 결과를 돌려주기까지 3.20초가 비었습니다. 그사이 검색 저장소에 기록을 저장하느라 2.90초를 썼습니다."),
    (c("R3", ttft_ms=7000, expected_ms=1500, waiting=3, queue_wait_ms=None, input_tokens=8000),
     "AI 모델 서버에서 앞선 요청 3건이 끝나기를 기다리느라 첫 글자가 나오기까지 7.00초가 걸렸습니다. 질문 길이로 보면 1.50초 안에 나와야 합니다."),
    (c("R3", ttft_ms=7000, expected_ms=1500, waiting=0, queue_wait_ms=6500, input_tokens=8000),
     "AI 모델 서버에서 차례를 기다리느라 첫 글자가 나오기까지 7.00초가 걸렸습니다. 질문 길이로 보면 1.50초 안에 나와야 합니다."),
    (c("R4", seconds=12.5, mb=3.2, ext="pdf", s_per_mb=3.906, baseline_s_per_mb=0.8),
     "3.2MB pdf 파일 내용을 읽는 데 12.50초가 걸렸습니다. 1MB당 3.91초로, 평소(0.80초)의 4.9배입니다."),
    (c("R4", seconds=12.5, mb=None, ext="pdf", s_per_mb=None, baseline_s_per_mb=None),
     "pdf 파일 내용을 읽는 데 12.50초가 걸렸습니다."),
    (c("R5", hold_s=2.3, first_chunk_gap_s=2.3, hold_span_s=2.3),
     "답을 다 만든 뒤 내보내도 되는지 확인하느라 2.30초 동안 사용자 화면에 아무것도 보내지 않았습니다."),
    (c("R6", retries=2, extra_s=29.03, span_ids=["run"]),
     "답의 근거를 확인하는 단계가 만든 답을 2번 버리고 다시 만들게 해서 29.03초가 더 걸렸습니다."),
    (c("R7", seconds=130.0, images=2, image_max_bytes=5 * 1024 * 1024),
     "AI 모델이 2분 10초 동안 첫 글자도 보내지 않아 시간 초과로 끝났습니다. 질문에 이미지 2장(가장 큰 것 5MB)이 들어 있었습니다."),
    (c("R7", seconds=130.0, images=None, image_max_bytes=None),
     "AI 모델이 2분 10초 동안 첫 글자도 보내지 않아 시간 초과로 끝났습니다."),
    (c("R8", tool="pandas_ai", tools={"pandas_ai": 2, "analyze_doc_table": 1}, failures=3, seconds=12.0, ratio=0.565,
       span_ids=["tool"]),
     "도구가 3번 실패했습니다(표 계산(스프레드시트) 2번, 문서 속 표 분석 1번). 실패한 호출에 12.00초, 요청 전체 시간의 56%를 썼습니다."),
    (c("R9", tool_output_chars=152000, tool_calls=2, input_tokens=131000),
     "바로 앞 도구 2개가 돌려준 글이 15만 자에 달해, AI 모델이 한 번에 읽을 수 있는 양을 넘었습니다."),
    (c("R9", tool_output_chars=0, tool_calls=0, input_tokens=None),
     "AI 모델에 넣은 글이 한 번에 읽을 수 있는 양을 넘었습니다."),
    (c("R10", ms=5200, baseline_ms=180),
     "AI 작업 준비(도구·스킬 불러오기)에 5.20초가 걸렸습니다. 평소에는 180.0ms입니다."),
    (c("R11", "tool", tool="pandas_ai", child_span_id="up", child_name="file.upload", status_code=404,
       failed_children=1, event=None),
     "표 계산(스프레드시트) 도구 안에서 「파일 서버에 올리기」 단계가 실패했는데(응답 코드 404), 도구는 실패를 알리지 않고 정상 결과처럼 돌려줬습니다."),
    (c("R11", "tool", tool="pandas_ai", child_span_id=None, child_name=None, status_code=None,
       failed_children=0, event="tool.error_swallowed", events=1),
     "표 계산(스프레드시트) 도구 안에서 오류가 났지만 실패로 알리지 않고 오류 내용을 결과 글로 돌려줘, AI가 그대로 다음 단계를 이어 갔습니다."),
    (c("C1", "db", ms=1001.1, baseline_ms=0.103, baseline_source="data", db_system="h2", operation="SELECT"),
     "데이터베이스 조회 한 번에 1.00초가 걸렸습니다. 평소에는 0.1ms입니다."),
    (c("C1", "db", ms=800, baseline_ms=None, baseline_source="default", db_system="h2", operation="INSERT"),
     "데이터베이스 저장 한 번에 800.0ms가 걸렸습니다."),
    (c("C2", "up", ms=457.0, parent_span_id="title", ratio=0.778, target="사내 AI 모델 서버"),
     "사내 AI 모델 서버의 응답을 457.0ms 기다렸습니다. 이 시간이 「AI 서버가 받은 대화 제목 만들기 요청」 단계 시간의 78%입니다."),
    (c("C3", "prep", ms=1109.2, baseline_ms=7.5, times=148.65),
     "「계정·대화방·AI 모델 찾기」 단계가 1.11초 걸렸습니다. 같은 단계의 평소 시간(7.5ms)의 148.7배입니다."),
    (c("C4", "up", chain=["up", "tool", "run", "root"], names=["file.upload", "execute_tool pandas_ai", "agent.run", "POST /chat"],
       origin_message="HTTP 404"),
     "「파일 서버에 올리기」 단계에서 난 오류가 위 단계 3곳(「POST /chat」까지)으로 이어져 요청이 실패했습니다."),
]


@pytest.mark.parametrize("cause, text", CASES, ids=[f"{x.rule_id}-{i}" for i, (x, _) in enumerate(CASES)])
def test_explain_sentence(cause, text):
    assert explain(T, cause) == text


_FORBIDDEN = re.compile(r"\b[RC]\d{1,2}\b|span|_id|_ms\b|_s\b|tok/s|\d+\.\d+\.\d+\.\d+|http://|evidence")


@pytest.mark.parametrize("cause, text", CASES, ids=[f"{x.rule_id}-{i}" for i, (x, _) in enumerate(CASES)])
def test_explain_has_no_internal_words(cause, text):
    assert not _FORBIDDEN.search(explain(T, cause))


def test_every_rule_has_a_template():
    from tracer.rules.explain import TEMPLATES
    assert {r.RULE_ID for r in RULES} <= set(TEMPLATES)


def test_run_rules_fills_explain():
    t = tr(sp("POST /chat", 0, 5, id="root", kind="server"),
           sp("execute_tool web_search", 0.5, 4.5, id="tool", parent="root"),
           sp("GET", 0.6, 3.9, id="x", parent="tool", kind="client",
              attrs={"http.request.method": "GET", "url.full": "http://192.168.1.51:8000/v1/chat/completions"}))
    [cause] = only(run_rules(t, Baseline({}), []), "C2")
    assert cause.explain.startswith("사내 AI 모델 서버의 응답을 3.30초 기다렸습니다.")


def test_unknown_rule_or_broken_evidence_gives_empty_text():
    assert explain(T, c("Z9")) == ""
    assert explain(T, c("R1")) == ""  # 근거 값이 없으면 문장을 만들지 않는다
