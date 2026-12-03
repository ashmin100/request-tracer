package dev.reqtrace.demo.chat;

import dev.reqtrace.demo.data.AiModel;
import dev.reqtrace.demo.data.ChatFile;
import dev.reqtrace.demo.data.ChatFileRepository;
import io.opentelemetry.instrumentation.annotations.SpanAttribute;
import io.opentelemetry.instrumentation.annotations.WithSpan;
import java.util.List;
import java.util.Map;
import org.springframework.context.ApplicationEventPublisher;
import org.springframework.stereotype.Component;
import tools.jackson.databind.json.JsonMapper;

/**
 * 답이 끝났을 때(status end): 답에 붙은 파일을 찾고, 가린 개인정보를 되돌리고, 답 금지어를 검사한 뒤
 * 완료 이벤트를 내고 브라우저로 보낼 end 이벤트를 만든다. 저장·제목은 이벤트 쪽에서 비동기로 한다.
 */
@Component
public class EndStep {

    /** 질문 한 건의 중계에 필요한 값. */
    public record Turn(long accountId, long domainId, String chatRoomId, String parentId, String questionId,
                       String question, List<String> questionFileIds, String answerId, AiModel model,
                       PolicyStep.Policy policy) {
    }

    private final ChatFileRepository files;
    private final Caches caches;
    private final ApplicationEventPublisher events;
    private final JsonMapper mapper;

    public EndStep(ChatFileRepository files, Caches caches, ApplicationEventPublisher events, JsonMapper mapper) {
        this.files = files;
        this.caches = caches;
        this.events = events;
        this.mapper = mapper;
    }

    @WithSpan("chat.relay_end")
    public String handle(Map<String, Object> end, @SpanAttribute("app.answer_id") String answerId, Turn turn) {
        List<String> answerFileIds = stringList(end.get("file_id"));
        List<ChatFile> answerFiles = answerFileIds.isEmpty() ? List.of()
                : files.findByDomainIdAndIdIn(turn.domainId(), answerFileIds);
        end.put("files", answerFiles.stream().map(HistoryStep::fileMeta).toList());

        Object fullMessage = end.get("full_message");
        String answer = PiiMasker.unmask(fullMessage == null ? null : fullMessage.toString(),
                caches.piiOriginals.get(answerId));
        caches.piiOriginals.remove(answerId);
        if (turn.policy().filterEnabled() && !ForbiddenWords.find(answer, turn.policy().blockWords()).isEmpty()) {
            answer = turn.policy().answerBlockMessage();
            end.put("answer_blocked", true);
        }
        if (answer != null) {
            end.put("full_message", answer);
        }
        end.put("parentChatMsgId", turn.questionId());
        end.put("chatMessageId", answerId);

        Object taskId = end.get("deepResearchTaskId");
        @SuppressWarnings("unchecked")
        Map<String, Object> citations = end.get("citations") instanceof Map<?, ?> m ? (Map<String, Object>) m : Map.of();
        publish(turn, answer == null ? "" : answer, taskId == null ? null : taskId.toString(), citations,
                turn.parentId() == null);
        return mapper.writeValueAsString(end);
    }

    /** 끝(end) 없이 멈췄거나 끊겼을 때, 그때까지 받은 답으로 저장만 한다(제목은 만들지 않는다). */
    public void savePartial(Turn turn, String partial) {
        caches.piiOriginals.remove(turn.answerId());
        publish(turn, partial, null, Map.of(), false);
    }

    /** 질문·답 저장과 후처리를 이벤트로 넘긴다. 처리는 ChatEventListeners 가 비동기로 한다. */
    void publish(Turn turn, String answer, String researchTaskId, Map<String, Object> citations, boolean firstTurn) {
        events.publishEvent(new ChatCompletedEvent(turn.accountId(), turn.domainId(), turn.chatRoomId(), turn.parentId(),
                turn.questionId(), turn.question(), turn.questionFileIds(), turn.answerId(), answer, researchTaskId,
                citations, turn.model(), firstTurn));
    }

    private static List<String> stringList(Object value) {
        if (value instanceof List<?> list) {
            return list.stream().map(String::valueOf).toList();
        }
        return List.of();
    }
}
