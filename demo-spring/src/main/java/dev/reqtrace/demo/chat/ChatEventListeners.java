package dev.reqtrace.demo.chat;

import dev.reqtrace.demo.data.ChatMessage;
import dev.reqtrace.demo.data.ChatMessageLog;
import dev.reqtrace.demo.data.ChatMessageRepository;
import dev.reqtrace.demo.data.ChatRoom;
import dev.reqtrace.demo.data.ChatRoomRepository;
import dev.reqtrace.demo.data.Server;
import dev.reqtrace.demo.data.ServerRepository;
import io.opentelemetry.instrumentation.annotations.WithSpan;
import java.util.LinkedHashMap;
import java.util.Map;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.data.elasticsearch.core.ElasticsearchOperations;
import org.springframework.scheduling.annotation.Async;
import org.springframework.stereotype.Component;
import org.springframework.transaction.event.TransactionalEventListener;

/**
 * 응답 경로 밖에서 도는 후처리. 트랜잭션이 없으면 바로 실행된다(fallbackExecution).
 * 메시지·채팅방은 저장소로 저장하고(저장 뒤 색인 새로 고침), 사용 기록은 새로 고침 없이 바로 쓴다.
 */
@Component
public class ChatEventListeners {

    private static final Logger log = LoggerFactory.getLogger(ChatEventListeners.class);

    private final ChatMessageRepository messages;
    private final ChatRoomRepository rooms;
    private final ElasticsearchOperations es;
    private final ServerRepository servers;
    private final TitleClient titles;
    private final QuotaStep quota;
    private final Caches caches;

    public ChatEventListeners(ChatMessageRepository messages, ChatRoomRepository rooms, ElasticsearchOperations es,
                              ServerRepository servers, TitleClient titles, QuotaStep quota, Caches caches) {
        this.messages = messages;
        this.rooms = rooms;
        this.es = es;
        this.servers = servers;
        this.titles = titles;
        this.quota = quota;
        this.caches = caches;
    }

    @Async("chatTaskExecutor")
    @TransactionalEventListener(fallbackExecution = true)
    @WithSpan("chat.question_log")
    public void onQuestion(QuestionLogEvent event) {
        es.save(new ChatMessageLog(event.accountId(), event.domainId(), "question", event.modelId()));
    }

    /** 질문·답 저장 → 인용 합치기 → (첫 질문이면) 제목 생성 → 사용 기록 → 사용량 다시 읽기(다른 스레드 풀). */
    @Async("chatTaskExecutor")
    @TransactionalEventListener(fallbackExecution = true)
    @WithSpan("chat.complete")
    public void onCompleted(ChatCompletedEvent event) {
        String questionType = event.questionFileIds().isEmpty() ? "question" : "multiMedia";
        messages.save(new ChatMessage(event.questionId(), event.chatRoomId(), event.domainId(), event.parentId(),
                questionType, event.question(), event.questionFileIds()));
        ChatMessage answer = new ChatMessage(event.answerId(), event.chatRoomId(), event.domainId(), event.questionId(),
                "answer", event.answer(), null);
        answer.setResearchTaskId(event.researchTaskId());
        messages.save(answer);

        ChatRoom room = rooms.findById(event.chatRoomId()).filter(r -> r.getDomainId() == event.domainId()).orElse(null);
        if (room != null) {
            mergeCitations(room, event.citations());
            if (event.firstTurn()) {
                generateTitle(room, event);
            }
            rooms.save(room);
            caches.rooms.remove(event.domainId() + ":" + event.chatRoomId());
        }
        es.save(new ChatMessageLog(event.accountId(), event.domainId(), "answer", event.model().getId()));
        log.info("채팅 저장 완료 chatRoomId={} answerId={} 제목={}", event.chatRoomId(), event.answerId(),
                room == null ? null : room.getTitle());
        quota.refreshUsage(event.domainId(), event.accountId(), event.model().getServiceName());
    }

    private void mergeCitations(ChatRoom room, Map<String, Object> citations) {
        if (citations == null || citations.isEmpty()) {
            return;
        }
        Map<String, Object> merged = new LinkedHashMap<>();
        if (room.getCitations() != null) {
            merged.putAll(room.getCitations());
        }
        merged.putAll(citations);
        room.setCitations(merged);
    }

    /** 제목 생성이 실패해도 저장은 그대로 둔다. */
    private void generateTitle(ChatRoom room, ChatCompletedEvent event) {
        try {
            String baseUrl = servers.findFirstByServerTypeAndRole("AI", Server.MASTER).orElseThrow().getBaseUrl();
            String title = titles.generate(baseUrl, event.question(), event.answer(), event.model(),
                    event.accountId(), event.domainId());
            if (title != null) {
                room.setTitle(title);
            }
        } catch (RuntimeException e) {
            log.warn("채팅방 제목 생성 실패 chatRoomId={}: {}", event.chatRoomId(), e.toString());
        }
    }
}
