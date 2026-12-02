"""입력·출력 보기(개발 서버에서만 남는 원문)와 대화(채팅방) 보기."""

import json

from fastapi.testclient import TestClient

from main import create_app
from tests.factory import llm, sp, tr, us
from tests.test_api import FakeStore
from tracer.io import span_io

R1, R2, R3, R4 = "11" * 16, "22" * 16, "33" * 16, "44" * 16
LONG_Q = "엑셀 파일의 2분기 매출을 지역별로 정리하고 전년 같은 분기와 비교해 증감률이 큰 지역 세 곳을 알려 줘. 표로 보여 주면 좋겠어."


def chat(tid, t0, room, query, answer, inp=1000, out=100, error=False):
    msgs = json.dumps([{"role": "user", "content": query}], ensure_ascii=False)
    return tr(
        sp("POST /chat", t0, t0 + 5, id=f"{tid}r", kind="server", attrs={"app.chatroom.id": room},
           error=error, msg="500" if error else None),
        sp("agent.run", t0 + 0.1, t0 + 5, id=f"{tid}run", parent=f"{tid}r",
           attrs={"app.request.query": query, "app.response.text": answer}),
        llm(t0 + 1, t0 + 4, parent=f"{tid}run", inp=inp, out=out, id=f"{tid}l",
            attrs={"gen_ai.input.messages": msgs, "gen_ai.output.messages": "그냥 글자 응답"}),
        sp("execute_tool web_search", t0 + 4, t0 + 4.5, parent=f"{tid}run",
           attrs={"gen_ai.tool.call.arguments": '{"query": "날씨"}', "gen_ai.tool.call.result": "맑음"}),
        trace_id=tid,
    )


def traces():
    return [
        chat(R1, 0, "room-a", "안녕", "안녕하세요"),
        chat(R2, 60, "room-a", LONG_Q, "표로 정리했습니다 " * 30, inp=5000, out=800, error=True),
        chat(R3, 30, "room-b", "환율 알려 줘", "1,380원입니다"),
        tr(sp("GET /health", 90, 90.1, id="h", kind="server"), trace_id=R4),
    ]


def test_span_io_parses_json_and_reads_fallback_names():
    t = traces()[0]
    by = {s.name: span_io(s) for s in t.spans}
    assert by["chat qwen"] == {"input": [{"role": "user", "content": "안녕"}], "output": "그냥 글자 응답"}
    assert by["execute_tool web_search"] == {"input": {"query": "날씨"}, "output": "맑음"}
    assert by["agent.run"] == {"input": "안녕", "output": "안녕하세요"}
    assert by["POST /chat"] is None
    old = sp("chat qwen", 0, 1, attrs={"gen_ai.prompt": "옛 이름 입력", "gen_ai.completion": "옛 이름 출력"})
    assert span_io(old) == {"input": "옛 이름 입력", "output": "옛 이름 출력"}
    broken = sp("chat qwen", 0, 1, attrs={"gen_ai.input.messages": "[깨진 json"})
    assert span_io(broken) == {"input": "[깨진 json", "output": None}


def client():
    return TestClient(create_app(store=FakeStore(traces()), web_dir=None))


def test_detail_has_query_answer_and_span_io():
    with client() as c:
        d = c.get(f"/api/traces/{R1}").json()
        assert (d["query"], d["answer"]) == ("안녕", "안녕하세요")
        assert d["chatroom_id"] == "room-a"
        llm_span = next(s for s in d["spans"] if s["name"] == "chat qwen")
        assert llm_span["io"]["input"][0]["content"] == "안녕"
        assert next(s for s in d["spans"] if s["name"] == "POST /chat")["io"] is None
        h = c.get(f"/api/traces/{R4}").json()
        assert (h["query"], h["answer"], h["chatroom_id"]) == (None, None, None)


def test_list_query_preview_and_text_search():
    with client() as c:
        rows = {r["trace_id"]: r for r in c.get("/api/traces").json()}
        assert rows[R2]["query_preview"] == LONG_Q[:80] and rows[R4]["query_preview"] is None
        assert [r["trace_id"] for r in c.get("/api/traces", params={"q": "환율"}).json()] == [R3]
        assert [r["trace_id"] for r in c.get("/api/traces", params={"q": "room-a"}).json()] == [R2, R1]


def test_threads_list_and_one_thread():
    with client() as c:
        rows = c.get("/api/threads", params={"from": us(0), "to": us(100)}).json()
        assert [r["chatroom_id"] for r in rows] == ["room-a", "room-b"]  # 마지막 활동 최근 순
        a = rows[0]
        assert (a["requests"], a["errors"], a["tokens_in"], a["tokens_out"]) == (2, 1, 6000, 900)
        assert a["first_us"] == us(0) and a["last_us"] == us(65)
        assert a["total_ms"] == 10000.0 and a["last_query_preview"] == LONG_Q[:80]
        assert isinstance(a["causes"], list)
        assert set(a) == {"chatroom_id", "requests", "first_us", "last_us", "total_ms", "tokens_in", "tokens_out",
                          "errors", "causes", "last_query_preview"}
        assert [r["chatroom_id"] for r in c.get("/api/threads", params={"q": "환율"}).json()] == ["room-b"]
        body = c.get("/api/threads/room-a").json()
        assert body["chatroom_id"] == "room-a"
        one = body["requests"]
        assert [r["trace_id"] for r in one] == [R1, R2]  # 시간순
        assert one[0]["query"] == "안녕" and one[1]["error"] is True
        assert len(one[1]["answer_preview"]) <= 200 and one[1]["tokens_in"] == 5000
        assert c.get("/api/threads/no-such-room").json() == {"chatroom_id": "no-such-room", "requests": []}
