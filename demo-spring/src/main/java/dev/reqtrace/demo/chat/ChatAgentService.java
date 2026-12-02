package dev.reqtrace.demo.chat;

import dev.reqtrace.demo.auth.DemoPrincipal;
import dev.reqtrace.demo.data.ChatFile;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.UUID;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.http.HttpStatus;
import org.springframework.stereotype.Service;
import org.springframework.web.reactive.function.client.WebClientRequestException;
import org.springframework.web.reactive.function.client.WebClientResponseException;
import org.springframework.web.server.ResponseStatusException;
import reactor.core.publisher.Flux;
import tools.jackson.databind.json.JsonMapper;

/**
 * 채팅 한 건: 준비 → 정책 → 이전 대화 → 본문 → 한도 → 정지 목록 등록 → AI 서버 스트림 중계.
 * 앞 단계는 요청 스레드에서 끝나고, AI 서버 호출과 중계는 Flux 를 구독할 때(Netty 스레드) 시작된다.
 * 질문이 금지어에 걸리면 AI 서버를 부르지 않고 end 하나만 보낸다. 한도를 넘으면 403.
 */
@Service
public class ChatAgentService {

    private static final Logger log = LoggerFactory.getLogger(ChatAgentService.class);

    private final PrepareStep prepare;
    private final PolicyStep policy;
    private final HistoryStep history;
    private final RequestBuildStep builder;
    private final QuotaStep quota;
    private final StopRegistry stops;
    private final ServerToken serverToken;
    private final AiStreamClient ai;
    private final StreamRelay relay;
    private final EndStep endStep;
    private final JsonMapper mapper;

    public ChatAgentService(PrepareStep prepare, PolicyStep policy, HistoryStep history, RequestBuildStep builder,
                            QuotaStep quota, StopRegistry stops, ServerToken serverToken, AiStreamClient ai,
                            StreamRelay relay, EndStep endStep, JsonMapper mapper) {
        this.prepare = prepare;
        this.policy = policy;
        this.history = history;
        this.builder = builder;
        this.quota = quota;
        this.stops = stops;
        this.serverToken = serverToken;
        this.ai = ai;
        this.relay = relay;
        this.endStep = endStep;
        this.mapper = mapper;
    }

    public Flux<Object> chatStream(ChatAgentRequest req, DemoPrincipal me, String fault) {
        if (req.messageData() == null || req.messageData().isBlank()) {
            throw new ResponseStatusException(HttpStatus.BAD_REQUEST, "messageData 가 비어 있습니다");
        }
        log.info("채팅 요청 accountId={} chatRoomId={} 이어서={}", me.accountId(), req.chatRoomId(),
                req.parentChatMsgId() != null);
        String questionId = UUID.randomUUID().toString();
        String answerId = UUID.randomUUID().toString();

        PrepareStep.Prepared setup = prepare.prepare(me.accountId(), me.domainId(), req.chatRoomId(), req.llmModelId(), fault);
        PolicyStep.Policy rules = policy.apply(me.domainId(), setup.model(), answerId, req.messageData());
        if (rules.blockedMessage() != null) {
            EndStep.Turn blocked = new EndStep.Turn(me.accountId(), me.domainId(), setup.room().getId(),
                    req.parentChatMsgId(), questionId, req.messageData(), List.of(), answerId, setup.model(), rules);
            endStep.publish(blocked, rules.blockedMessage(), null, Map.of(), false);
            return Flux.just(event("end", Map.of("full_message", rules.blockedMessage(), "question_blocked", true,
                    "parentChatMsgId", questionId, "chatMessageId", answerId)));
        }
        HistoryStep.History past = history.build(setup.room().getId(), me.domainId(), req.parentChatMsgId(),
                questionId, rules.question(), req.fileIds());
        RequestBuildStep.Built built = builder.build(req, setup.room(), setup.model(), me.accountId(), me.domainId(), past);
        String body = mapper.writeValueAsString(built.body());
        if (!quota.available(me.domainId(), me.accountId(), setup.model().getServiceName())) {
            return Flux.error(new ResponseStatusException(HttpStatus.FORBIDDEN, "TOKEN_QUOTA_EXCEEDED"));
        }

        stops.register(answerId);
        EndStep.Turn turn = new EndStep.Turn(me.accountId(), me.domainId(), setup.room().getId(), req.parentChatMsgId(),
                questionId, req.messageData(), past.files().stream().map(ChatFile::getId).toList(), answerId,
                setup.model(), rules);
        return relay.relay(ai.post(built.baseUrl(), built.path(), body, serverToken.authorization(), fault),
                        questionId, answerId, () -> stops.isStopRequested(answerId),
                        end -> endStep.handle(end, answerId, turn), partial -> endStep.savePartial(turn, partial))
                .onErrorResume(WebClientResponseException.class, e -> {
                    log.warn("AI 서버 오류 응답 {} {}", e.getStatusCode(), built.path());
                    String text = e.getResponseBodyAsString();
                    return Flux.just(error("AI 서버 응답 " + e.getStatusCode().value() + ": "
                            + text.substring(0, Math.min(text.length(), 300))));
                })
                .onErrorResume(WebClientRequestException.class, e -> {
                    log.warn("AI 서버 연결 실패 {}: {}", built.path(), e.toString());
                    return Flux.just(error("AI 서버에 연결하지 못했습니다"));
                })
                .onErrorResume(e -> {
                    log.error("스트림 처리 오류 answerId={}", answerId, e);
                    return Flux.just(error("스트림 처리 중 오류가 발생했습니다"));
                })
                .doFinally(signal -> stops.unregister(answerId));
    }

    public boolean stop(String answerId) {
        return stops.requestStop(answerId);
    }

    private static Map<String, Object> event(String status, Map<String, Object> fields) {
        Map<String, Object> out = new LinkedHashMap<>();
        out.put("success", true);
        out.put("status", status);
        out.putAll(fields);
        return out;
    }

    private static Map<String, Object> error(String message) {
        Map<String, Object> out = new LinkedHashMap<>();
        out.put("success", false);
        out.put("status", "error");
        out.put("message", message);
        return out;
    }
}
