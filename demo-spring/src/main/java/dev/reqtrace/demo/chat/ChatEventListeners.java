package dev.reqtrace.demo.chat;

import dev.reqtrace.demo.data.ChatMessage;
import dev.reqtrace.demo.data.ChatMessageRepository;
import dev.reqtrace.demo.data.ChatRoom;
import dev.reqtrace.demo.data.ChatRoomRepository;
import dev.reqtrace.demo.data.ServerRepository;
import dev.reqtrace.demo.data.UsageLog;
import dev.reqtrace.demo.data.UsageLogRepository;
import io.opentelemetry.instrumentation.annotations.WithSpan;
import java.util.LinkedHashMap;
import java.util.Map;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.scheduling.annotation.Async;
import org.springframework.stereotype.Component;
import org.springframework.transaction.event.TransactionalEventListener;
import tools.jackson.core.type.TypeReference;
import tools.jackson.databind.json.JsonMapper;

/** 응답 경로 밖에서 도는 후처리. 트랜잭션이 없으면 바로 실행된다(fallbackExecution). */
@Component
public class ChatEventListeners {

    private static final Logger log = LoggerFactory.getLogger(ChatEventListeners.class);

    private final ChatMessageRepository messages;
    private final ChatRoomRepository rooms;
    private final UsageLogRepository usageLogs;
    private final ServerRepository servers;
    private final TitleClient titles;
    private final QuotaStep quota;
    private final Caches caches;
    private final JsonMapper mapper;

    public ChatEventListeners(ChatMessageRepository messages, ChatRoomRepository rooms, UsageLogRepository usageLogs,
                              ServerRepository servers, TitleClient titles, QuotaStep quota, Caches caches,
                              JsonMapper mapper) {
        this.messages = messages;
        this.rooms = rooms;
        this.usageLogs = usageLogs;
        this.servers = servers;
        this.titles = titles;
        this.quota = quota;
        this.caches = caches;
        this.mapper = mapper;
    }

    @Async("chatTaskExecutor")
    @TransactionalEventListener(fallbackExecution = true)
    @WithSpan("chat.question_log")
    public void onQuestion(QuestionLogEvent event) {
        usageLogs.save(new UsageLog(event.accountId(), event.domainId(), "question", event.modelId()));
    }

    /** 질문·답 저장 → 인용 합치기 → (첫 질문이면) 제목 생성 → 사용 기록 → 사용량 갱신(다른 스레드 풀). */
    @Async("chatTaskExecutor")
    @TransactionalEventListener(fallbackExecution = true)
    @WithSpan("chat.complete")
    public void onCompleted(ChatCompletedEvent event) {
        messages.save(new ChatMessage(event.questionId(), event.chatRoomId(), event.domainId(), event.parentId(), "user",
                event.question(), String.join(",", event.questionFileIds())));
        ChatMessage answer = new ChatMessage(event.answerId(), event.chatRoomId(), event.domainId(), event.questionId(),
                "assistant", event.answer(), null);
        answer.setResearchTaskId(event.researchTaskId());
        messages.save(answer);

        ChatRoom room = rooms.findByIdAndDomainId(event.chatRoomId(), event.domainId()).orElse(null);
        if (room != null) {
            mergeCitations(room, event.citations());
            if (event.firstTurn()) {
                generateTitle(room, event);
            }
            rooms.save(room);
            caches.rooms.remove(event.domainId() + ":" + event.chatRoomId());
        }
        usageLogs.save(new UsageLog(event.accountId(), event.domainId(), "answer", event.model().getId()));
        log.info("채팅 저장 완료 chatRoomId={} answerId={} 제목={}", event.chatRoomId(), event.answerId(),
                room == null ? null : room.getTitle());
        quota.addUsage(event.accountId(), event.answer().length());
    }

    private void mergeCitations(ChatRoom room, Map<String, Object> citations) {
        if (citations == null || citations.isEmpty()) {
            return;
        }
        Map<String, Object> merged = new LinkedHashMap<>();
        if (room.getCitations() != null && !room.getCitations().isBlank()) {
            merged.putAll(mapper.readValue(room.getCitations(), new TypeReference<Map<String, Object>>() {
            }));
        }
        merged.putAll(citations);
        room.setCitations(mapper.writeValueAsString(merged));
    }

    /** 제목 생성이 실패해도 저장은 그대로 둔다. */
    private void generateTitle(ChatRoom room, ChatCompletedEvent event) {
        try {
            String baseUrl = servers.findFirstByServerType("AI").orElseThrow().getBaseUrl();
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
