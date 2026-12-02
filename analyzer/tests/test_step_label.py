"""단계 한국어 이름(step_label)과 나가는 호출 대상 이름(call_target_label)."""

import pytest

from tests.factory import sp
from tracer.spans import call_target_label, step_label


@pytest.mark.parametrize("name, label", [
    ("chat.submit", "질문 보내기(브라우저)"),
    ("chat.authenticate", "로그인 확인"),
    ("chat.prepare", "계정·대화방·AI 모델 찾기"),
    ("chat.policy", "회사 보안 정책 읽기"),
    ("chat.history", "이전 대화 불러오기"),
    ("chat.build_request", "AI 서버에 보낼 요청 만들기"),
    ("chat.quota", "사용량 한도 확인"),
    ("chat.relay_end", "답 받기 마무리"),
    ("chat.complete", "질문·답 저장"),
    ("chat.title", "대화 제목 만들기"),
    ("agent.prepare", "AI 작업 준비(도구·스킬 불러오기)"),
    ("agent.run", "AI가 답 만들기"),
    ("stream.hold", "답 내보내기 전 확인"),
    ("es.write", "검색 저장소에 기록"),
    ("file.download", "파일 서버에서 내려받기"),
    ("content.precheck", "보내기 전 금지어·개인정보 검사"),
    ("Transaction.commit", "데이터베이스 저장 확정"),
])
def test_known_steps(name, label):
    assert step_label(sp(name, 0, 1)) == label


def test_tools_use_confirmed_korean_names_and_keep_unknown_ones():
    assert step_label(sp("execute_tool pandas_ai", 0, 1)) == "도구: 표 계산(스프레드시트)"
    assert step_label(sp("execute_tool task", 0, 1)) == "도구: 보조 AI에게 일 맡기기"
    assert step_label(sp("execute_tool tavily_search", 0, 1)) == "도구: tavily_search"


def test_llm_subagent_and_parse():
    assert step_label(sp("chat vllm-qwen", 0, 1, attrs={"app.agent.layer": "main"})) == "AI 모델 호출"
    assert step_label(sp("chat vllm-qwen", 0, 1, attrs={"app.agent.layer": "in_tool"})) == "도구 안에서 AI 모델 호출"
    assert step_label(sp("subagent skill-executor", 0, 1)) == "보조 AI(스킬 실행)"
    assert step_label(sp("subagent other", 0, 1)) == "보조 AI(other)"
    assert step_label(sp("parse csv", 0, 1)) == "첨부 파일 읽기(csv)"


def test_database_steps():
    assert step_label(sp("SELECT demo.accounts", 0, 1)) == "데이터베이스 조회: 계정"
    assert step_label(sp("INSERT demo.chat_messages", 0, 1)) == "데이터베이스 저장: 대화 내용"
    assert step_label(sp("ChatRoomRepository.findByIdAndDomainId", 0, 1)) == "데이터베이스 작업: 대화방"
    assert step_label(sp("Session.find dev.reqtrace.demo.data.TokenQuota", 0, 1)) == "데이터베이스 작업: 사용량 한도"
    assert step_label(sp("SELECT demo.unknown_table", 0, 1)) == "데이터베이스 조회: unknown_table"


def test_http_routes_by_direction():
    assert step_label(sp("POST /api/chat-agent/stream", 0, 1, kind="server")) == "웹 서버가 받은 채팅 질문"
    assert step_label(sp("POST /api/chat/text-stream", 0, 1, kind="server")) == "AI 서버가 받은 질문"
    bare = sp("POST", 0, 1, kind="client", attrs={"url.full": "http://127.0.0.1:8101/api/chat/text-stream"})
    assert step_label(bare) == "AI 서버로 질문 넘기기"
    model = sp("POST", 0, 1, kind="client", attrs={"http.url": "http://192.168.1.51:8000/v1/chat/completions"})
    assert step_label(model) == "사내 AI 모델 서버 호출"


def test_unknown_names_fall_back_to_original():
    assert step_label(sp("POST /chat", 0, 1, kind="server")) == "POST /chat"
    assert step_label(sp("GET", 0, 1, kind="client", attrs={"url.full": "http://x.example/a/123"})) == "GET /a/{id}"
    assert step_label(sp("something.else", 0, 1)) == "something.else"


def test_call_target_label_never_shows_internal_address():
    def client(url):
        return sp("POST", 0, 1, kind="client", attrs={"url.full": url})
    assert call_target_label(client("http://192.168.1.51:8000/v1/chat/completions")) == "사내 AI 모델 서버"
    assert call_target_label(client("https://api.openai.com/v1/chat/completions")) == "회사 밖 AI 모델 서버(api.openai.com)"
    assert call_target_label(client("http://10.0.0.7:9200/idx/_search")) == "사내 서버"
    assert call_target_label(client("http://vllm:8000/x")) == "사내 서버"
    assert call_target_label(client("https://api.search.example/q")) == "회사 밖 서버(api.search.example)"
    assert call_target_label(sp("GET", 0, 1, kind="client")) == "다른 서버"
