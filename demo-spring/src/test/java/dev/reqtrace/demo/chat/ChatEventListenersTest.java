package dev.reqtrace.demo.chat;

import static org.assertj.core.api.Assertions.assertThat;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.Mockito.mock;
import static org.mockito.Mockito.never;
import static org.mockito.Mockito.times;
import static org.mockito.Mockito.verify;
import static org.mockito.Mockito.verifyNoInteractions;
import static org.mockito.Mockito.when;

import dev.reqtrace.demo.data.AiModel;
import dev.reqtrace.demo.data.ChatMessage;
import dev.reqtrace.demo.data.ChatMessageLog;
import dev.reqtrace.demo.data.ChatMessageRepository;
import dev.reqtrace.demo.data.ChatRoom;
import dev.reqtrace.demo.data.ChatRoomRepository;
import dev.reqtrace.demo.data.ServerRepository;
import java.util.List;
import java.util.Map;
import java.util.Optional;
import org.junit.jupiter.api.Test;
import org.mockito.ArgumentCaptor;
import org.springframework.data.elasticsearch.core.ElasticsearchOperations;

class ChatEventListenersTest {

    private final ChatMessageRepository messages = mock(ChatMessageRepository.class);
    private final ChatRoomRepository rooms = mock(ChatRoomRepository.class);
    private final ElasticsearchOperations es = mock(ElasticsearchOperations.class);
    private final ServerRepository servers = mock(ServerRepository.class);
    private final TitleClient titles = mock(TitleClient.class);
    private final QuotaStep quota = mock(QuotaStep.class);
    private final ChatEventListeners listeners = new ChatEventListeners(messages, rooms, es, servers, titles, quota,
            new Caches());

    private static ChatCompletedEvent event(List<String> fileIds, Map<String, Object> citations) {
        return new ChatCompletedEvent(7L, 1L, "room", "a0", "q1", "질문", fileIds, "a1", "답", "task-1", citations,
                new AiModel("default", "qwen", "internal", null), false);
    }

    @Test
    void 질문과_답을_메시지_색인에_저장하고_사용_기록을_남기고_사용량을_다시_읽는다() {
        when(rooms.findById("room")).thenReturn(Optional.empty());

        listeners.onCompleted(event(List.of("f1"), Map.of()));

        ArgumentCaptor<ChatMessage> saved = ArgumentCaptor.forClass(ChatMessage.class);
        verify(messages, times(2)).save(saved.capture());
        ChatMessage question = saved.getAllValues().get(0);
        ChatMessage answer = saved.getAllValues().get(1);
        assertThat(question.getId()).isEqualTo("q1");
        assertThat(question.getParentId()).isEqualTo("a0");
        assertThat(question.role()).isEqualTo("user");
        assertThat(question.getFileIds()).containsExactly("f1");
        assertThat(answer.getParentId()).isEqualTo("q1");
        assertThat(answer.role()).isEqualTo("assistant");
        assertThat(answer.getResearchTaskId()).isEqualTo("task-1");
        verify(es).save(any(ChatMessageLog.class));
        verify(quota).refreshUsage(1L, 7L, null);
        verifyNoInteractions(titles);
    }

    @Test
    void 채팅방의_인용을_합쳐_다시_저장한다() {
        ChatRoom room = new ChatRoom("room", 1L, 7L);
        room.setCitations(Map.of("1", Map.of("url", "a")));
        when(rooms.findById("room")).thenReturn(Optional.of(room));

        listeners.onCompleted(event(List.of(), Map.of("2", Map.of("url", "b"))));

        verify(rooms).save(room);
        assertThat(room.getCitations()).containsOnlyKeys("1", "2");
    }

    @Test
    void 다른_도메인_채팅방은_건드리지_않는다() {
        when(rooms.findById("room")).thenReturn(Optional.of(new ChatRoom("room", 2L, 7L)));

        listeners.onCompleted(event(List.of(), Map.of("2", Map.of("url", "b"))));

        verify(rooms, never()).save(any());
    }
}
