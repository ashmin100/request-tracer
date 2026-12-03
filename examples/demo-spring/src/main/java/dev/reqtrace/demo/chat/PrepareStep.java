package dev.reqtrace.demo.chat;

import dev.reqtrace.demo.data.Account;
import dev.reqtrace.demo.data.AccountRepository;
import dev.reqtrace.demo.data.AiModel;
import dev.reqtrace.demo.data.AiModelRepository;
import dev.reqtrace.demo.data.ChatRoom;
import dev.reqtrace.demo.data.ChatRoomRepository;
import io.opentelemetry.instrumentation.annotations.SpanAttribute;
import io.opentelemetry.instrumentation.annotations.WithSpan;
import java.time.Duration;
import java.util.UUID;
import java.util.regex.Pattern;
import org.springframework.context.ApplicationEventPublisher;
import org.springframework.http.HttpStatus;
import org.springframework.stereotype.Component;
import org.springframework.web.server.ResponseStatusException;

/** 계정 → 채팅방(캐시, 없으면 ES) → 모델을 찾고, 질문 기록 이벤트를 낸다. */
@Component
public class PrepareStep {

    /** 브라우저가 만드는 채팅방 id 는 이 모양만 받는다. */
    private static final Pattern CHATROOM_ID = Pattern.compile("demo-[0-9a-f-]{36}");
    private static final long SLOW_DB_MS = 1000;
    private static final Duration ROOM_TTL = Duration.ofMinutes(10);

    public record Prepared(Account account, ChatRoom room, AiModel model) {
    }

    private final AccountRepository accounts;
    private final ChatRoomRepository rooms;
    private final AiModelRepository models;
    private final Caches caches;
    private final ApplicationEventPublisher events;

    public PrepareStep(AccountRepository accounts, ChatRoomRepository rooms, AiModelRepository models, Caches caches,
                       ApplicationEventPublisher events) {
        this.accounts = accounts;
        this.rooms = rooms;
        this.models = models;
        this.caches = caches;
        this.events = events;
    }

    /** fault 가 slow_db 면 계정 조회를 DB 안에서 1초 늦춘다. */
    @WithSpan("chat.prepare")
    public Prepared prepare(@SpanAttribute("app.account_id") long accountId, @SpanAttribute("app.domain_id") long domainId,
                            String chatRoomId, String llmModelId, String fault) {
        Account account = ("slow_db".equals(fault) ? accounts.findByIdSlowly(accountId, SLOW_DB_MS)
                : accounts.findById(accountId))
                .orElseThrow(() -> new ResponseStatusException(HttpStatus.UNAUTHORIZED, "계정이 없습니다"));
        ChatRoom room = room(domainId, accountId, chatRoomId);
        AiModel model = models.findById(llmModelId == null ? AiModel.DEFAULT_ID : llmModelId)
                .orElseThrow(() -> new ResponseStatusException(HttpStatus.BAD_REQUEST, "모델이 없습니다"));
        events.publishEvent(new QuestionLogEvent(accountId, domainId, model.getId()));
        return new Prepared(account, room, model);
    }

    /** 처음 보는 채팅방 id 면 새로 만든다. id 가 없으면 서버가 정한다. */
    private ChatRoom room(long domainId, long accountId, String chatRoomId) {
        String id = chatRoomId == null || chatRoomId.isBlank() ? "demo-" + UUID.randomUUID() : chatRoomId;
        if (!CHATROOM_ID.matcher(id).matches()) {
            throw new ResponseStatusException(HttpStatus.BAD_REQUEST, "채팅방 id 형식이 맞지 않습니다");
        }
        String key = domainId + ":" + id;
        ChatRoom cached = caches.rooms.get(key);
        if (cached != null) {
            return cached;
        }
        ChatRoom room = rooms.findById(id)
                .filter(r -> r.getDomainId() == domainId)
                .orElseGet(() -> rooms.save(new ChatRoom(id, domainId, accountId)));
        caches.rooms.put(key, room, ROOM_TTL);
        return room;
    }
}
