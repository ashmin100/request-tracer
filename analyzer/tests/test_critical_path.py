from tests.factory import sp, tr
from tracer.critical_path import critical_path


def test_follows_last_finishing_child_then_walks_back():
    t = tr(sp("root", 0, 10, id="r"),
           sp("a", 0, 4, id="a", parent="r"), sp("b", 1, 3, id="b", parent="r"), sp("c", 4.5, 9, id="c", parent="r"),
           sp("c1", 5, 8, id="c1", parent="c"))
    assert critical_path(t) == {"r", "a", "c", "c1"}


def test_child_running_past_parent_end_stays_on_path():
    t = tr(sp("root", 0, 5, id="r"), sp("bg", 4, 9, id="bg", parent="r"), sp("x", 0, 3, id="x", parent="r"))
    assert critical_path(t) == {"r", "bg", "x"}


def test_each_root_is_walked():
    t = tr(sp("front", 0, 2, id="f"), sp("orphan", 0, 1, id="o", parent="missing"))
    assert critical_path(t) == {"f", "o"}


def test_child_overlapping_the_chosen_one_is_not_on_path():
    # d 는 c 와 겹쳐 돌았다(c 가 시작한 4.5초에 아직 안 끝남). c 앞에서 기다린 것은 a 다
    t = tr(sp("root", 0, 10, id="r"), sp("a", 0, 4, id="a", parent="r"),
           sp("d", 3, 6, id="d", parent="r"), sp("c", 4.5, 9, id="c", parent="r"))
    assert critical_path(t) == {"r", "a", "c"}


def test_streaming_server_span_outlives_short_client_span():
    # 스트리밍: 웹 서버의 나가는 호출 구간은 응답 머리를 받으면 끝나지만, AI 서버는 그 뒤로도 일한다
    t = tr(sp("POST /api/chat-agent/stream", 0, 130, id="w"), sp("POST", 0.02, 0.03, id="cl", parent="w", kind="client"),
           sp("POST /api/chat/text-stream", 0.023, 130, id="ai", parent="cl", kind="server"),
           sp("agent.run", 0.04, 130, id="run", parent="ai"), sp("execute_tool load", 1.6, 13.6, id="tool", parent="run"),
           sp("chat qwen", 0.25, 1.57, id="m1", parent="run"), sp("chat qwen", 13.62, 129, id="m2", parent="run"))
    assert {"cl", "ai", "run", "tool", "m1", "m2"} <= critical_path(t)


def test_background_work_after_response_does_not_take_over_the_path():
    # 응답 직전에 시작한 relay 가 응답 뒤 백그라운드 저장(@Async)을 띄워도, 요청이 기다린 것은 AI 서버 호출이다
    t = tr(sp("POST /api/chat-agent/stream", 0, 28.3, id="w"),
           sp("POST", 0.04, 0.05, id="cl", parent="w", kind="client"),
           sp("POST /api/chat/text-stream", 0.042, 28.3, id="ai", parent="cl", kind="server"),
           sp("chat.relay_end", 28.21, 28.22, id="relay", parent="w"),
           sp("save answer", 28.22, 28.9, id="bg", parent="relay"))
    on = critical_path(t)
    assert {"cl", "ai"} <= on and "relay" not in on
