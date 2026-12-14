package dev.reqtrace.demo.chat;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;
import static org.mockito.Mockito.mock;
import static org.mockito.Mockito.when;

import dev.reqtrace.demo.data.ChatFile;
import dev.reqtrace.demo.data.ChatFileRepository;
import dev.reqtrace.demo.data.ChatMessage;
import dev.reqtrace.demo.data.ChatMessageRepository;
import java.util.List;
import java.util.Map;
import java.util.Optional;
import org.junit.jupiter.api.Test;
import org.springframework.web.server.ResponseStatusException;

class HistoryStepTest {

    private static ChatMessage msg(String id, String parentId, String role) {
        return new ChatMessage(id, "room", 1L, parentId, "assistant".equals(role) ? "answer" : "question", id, null);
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

    @Test
    void 채팅방의_사용_중인_메시지를_읽어_질문은_user_답은_assistant_로_보내고_첨부를_붙인다() {
        ChatMessageRepository messages = mock(ChatMessageRepository.class);
        ChatFileRepository files = mock(ChatFileRepository.class);
        ChatFile old = new ChatFile("f0", 1L, "old.csv", 10);
        ChatFile now = new ChatFile("f1", 1L, "now.csv", 10);
        when(messages.findByChatRoomIdAndDomainIdAndUseStatus("room", 1L, "used")).thenReturn(List.of(
                new ChatMessage("q1", "room", 1L, null, "multiMedia", "질문", List.of("f0")),
                new ChatMessage("a1", "room", 1L, "q1", "answer", "답", null)));
        when(files.findByDomainIdAndIdIn(1L, List.of("f0"))).thenReturn(List.of(old));
        when(files.findById("now.csv")).thenReturn(Optional.empty());
        when(files.findFirstByDomainIdAndFilename(1L, "now.csv")).thenReturn(Optional.of(now));

        HistoryStep.History h = new HistoryStep(messages, files).build("room", 1L, "a1", "q2", "새 질문", List.of("now.csv"));

        assertThat(h.messages()).extracting(m -> m.get("role")).containsExactly("user", "assistant", "user");
        assertThat(h.messages()).extracting(m -> m.get("messagesId")).containsExactly("q1", "a1", "q2");
        assertThat(h.messages().get(0)).containsKey("metadata");
        assertThat(h.messages().get(1)).doesNotContainKey("metadata");
        assertThat(h.files()).containsExactly(now);
        assertThat(h.historyFileIds()).containsExactly("f0");
        @SuppressWarnings("unchecked")
        List<Map<String, Object>> sent = (List<Map<String, Object>>) ((Map<String, Object>) h.messages().get(2)
                .get("metadata")).get("files");
        assertThat(sent).extracting(f -> f.get("filename")).containsExactly("now");
    }

    @Test
    void 다른_도메인_첨부나_목록에_없는_첨부면_400() {
        ChatMessageRepository messages = mock(ChatMessageRepository.class);
        ChatFileRepository files = mock(ChatFileRepository.class);
        when(files.findById("f9")).thenReturn(Optional.of(new ChatFile("f9", 2L, "x.csv", 1)));
        when(files.findFirstByDomainIdAndFilename(1L, "f9")).thenReturn(Optional.empty());

        assertThatThrownBy(() -> new HistoryStep(messages, files).build("room", 1L, null, "q", "질문", List.of("f9")))
                .isInstanceOf(ResponseStatusException.class);
    }

    @Test
    void fileMetaSendsNameWithoutExtension() {
        // AI 서버는 filename 과 fileExt 를 "이름.확장자" 로 합친다. 이름에 확장자가 남으면 "x.pdf.pdf" 가 된다.
        assertThat(HistoryStep.fileMeta(new ChatFile("f1", 1L, "인구동향_3분기.PDF", 10)))
                .containsEntry("filename", "인구동향_3분기").containsEntry("fileExt", "pdf");
        assertThat(HistoryStep.fileMeta(new ChatFile("f2", 1L, "문서1", 10)))
                .containsEntry("filename", "문서1").containsEntry("fileExt", "");
    }
}
