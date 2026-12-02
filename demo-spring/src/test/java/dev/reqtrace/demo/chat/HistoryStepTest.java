package dev.reqtrace.demo.chat;

import static org.assertj.core.api.Assertions.assertThat;

import dev.reqtrace.demo.data.ChatMessage;
import java.util.List;
import org.junit.jupiter.api.Test;

class HistoryStepTest {

    private static ChatMessage msg(String id, String parentId, String role) {
        return new ChatMessage(id, "room", 1L, parentId, role, id, null);
    }

    @Test
    void 부모를_따라가_오래된_것부터_늘어놓는다() {
        List<ChatMessage> room = List.of(msg("a2", "q2", "assistant"), msg("q1", null, "user"),
                msg("a1", "q1", "assistant"), msg("q2", "a1", "user"), msg("other", null, "user"));
        assertThat(HistoryStep.chain(room, "a2")).extracting(ChatMessage::getId)
                .containsExactly("q1", "a1", "q2", "a2");
    }

    @Test
    void 순환이나_없는_부모에서_멈춘다() {
        List<ChatMessage> room = List.of(msg("x", "y", "user"), msg("y", "x", "assistant"));
        assertThat(HistoryStep.chain(room, "x")).extracting(ChatMessage::getId).containsExactly("y", "x");
        assertThat(HistoryStep.chain(room, "missing")).isEmpty();
        assertThat(HistoryStep.chain(room, null)).isEmpty();
    }
}
