package dev.reqtrace.demo.chat;

import static org.assertj.core.api.Assertions.assertThat;

import java.util.List;
import java.util.Map;
import java.util.concurrent.atomic.AtomicInteger;
import org.junit.jupiter.api.Test;
import reactor.core.publisher.Flux;
import tools.jackson.databind.json.JsonMapper;

class StreamRelayTest {

    private static final String START = "{\"success\": true, \"status\": \"start\"}";
    private static final String DELTA = "{\"success\": true, \"status\": \"streaming\", \"type\": \"content_block_delta\"}";
    private static final String TEXT = "{\"success\": true, \"status\": \"streaming\", \"type\": \"content_block_delta\","
            + " \"index\": 0, \"delta\": {\"type\": \"text_delta\", \"text\": \"부분\"}}";
    private static final String END = "{\"success\": true, \"status\": \"end\", \"full_message\": \"답\"}";

    private final StreamRelay relay = new StreamRelay(JsonMapper.builder().build());

    @SuppressWarnings("unchecked")
    private static Map<String, Object> map(Object o) {
        return (Map<String, Object>) o;
    }

    @Test
    void 시작에는_질문_답_id_를_붙이고_끝은_한_번만_처리한다() {
        AtomicInteger ends = new AtomicInteger();
        List<Object> out = relay.relay(Flux.just(START, DELTA, END, END), "q1", "a1", () -> false,
                end -> {
                    ends.incrementAndGet();
                    return "END:" + end.get("full_message");
                }, partial -> { }).collectList().block();

        assertThat(out).hasSize(3);
        assertThat(map(out.get(0))).containsEntry("parentChatMsgId", "q1").containsEntry("chatMessageId", "a1");
        assertThat(map(out.get(1))).containsEntry("type", "content_block_delta");
        assertThat(out.get(2)).isEqualTo("END:답");
        assertThat(ends).hasValue(1);
    }

    @Test
    void 정지_요청이_오면_더_내보내지_않는다() {
        AtomicInteger seen = new AtomicInteger();
        List<Object> out = relay.relay(Flux.just(START, DELTA, END), "q1", "a1", () -> seen.incrementAndGet() > 1,
                end -> "END", partial -> { }).collectList().block();
        assertThat(out).hasSize(1);
    }

    @Test
    void 실패_응답은_그대로_넘긴다() {
        String failed = "{\"success\": false, \"message\": \"오류\"}";
        List<Object> out = relay.relay(Flux.just(failed), "q1", "a1", () -> false, end -> "END", partial -> { }).collectList().block();
        assertThat(map(out.get(0))).containsEntry("success", false).containsEntry("message", "오류");
    }

    @Test
    void 끝_전에_끊기면_받은_만큼의_답을_한_번_넘긴다() {
        List<String> partials = new java.util.ArrayList<>();
        relay.relay(Flux.just(START, TEXT, TEXT, END), "q1", "a1", () -> false, end -> "END", partials::add)
                .take(3).collectList().block();
        assertThat(partials).containsExactly("부분부분");
    }

    @Test
    void 끝까지_받은_뒤에는_끊겨도_부분_답을_넘기지_않는다() {
        List<String> partials = new java.util.ArrayList<>();
        relay.relay(Flux.just(START, TEXT, END), "q1", "a1", () -> false, end -> "END", partials::add)
                .collectList().block();
        assertThat(partials).isEmpty();
    }
}
