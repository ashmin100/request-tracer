package dev.reqtrace.demo.chat;

import java.util.Map;
import java.util.concurrent.atomic.AtomicBoolean;
import java.util.function.BooleanSupplier;
import java.util.function.Consumer;
import java.util.function.Function;
import org.springframework.stereotype.Component;
import reactor.core.publisher.Flux;
import tools.jackson.core.JacksonException;
import tools.jackson.core.type.TypeReference;
import tools.jackson.databind.json.JsonMapper;

/**
 * AI 서버 SSE 조각을 status 에 따라 나눈다. start 에는 질문·답 id 를 붙이고, streaming 은 그대로,
 * end 는 한 번만 onEnd 로 넘긴다. 정지 요청이 오면 그 뒤 조각은 버린다.
 * end 전에 정지되거나 브라우저가 끊으면 그때까지 받은 답 글자를 onPartial 로 한 번 넘긴다.
 */
@Component
public class StreamRelay {

    private static final TypeReference<Map<String, Object>> MAP = new TypeReference<>() {
    };

    private final JsonMapper mapper;

    public StreamRelay(JsonMapper mapper) {
        this.mapper = mapper;
    }

    public Flux<Object> relay(Flux<String> raw, String questionId, String answerId, BooleanSupplier stopped,
                              Function<Map<String, Object>, Object> onEnd, Consumer<String> onPartial) {
        AtomicBoolean ended = new AtomicBoolean(false);
        AtomicBoolean stoppedEarly = new AtomicBoolean(false);
        StringBuilder partial = new StringBuilder();
        Runnable savePartial = () -> {
            if (ended.compareAndSet(false, true)) {
                onPartial.accept(partial.toString());
            }
        };
        return raw.takeWhile(chunk -> {
                    if (!stopped.getAsBoolean()) {
                        return true;
                    }
                    stoppedEarly.set(true);
                    return false;
                })
                .concatMap(chunk -> {
                    Map<String, Object> event = parse(chunk);
                    if (event == null) {
                        return Flux.empty();
                    }
                    if (!"true".equals(String.valueOf(event.get("success")))) {
                        return Flux.just(event);
                    }
                    String status = String.valueOf(event.get("status")).toLowerCase();
                    return switch (status) {
                        case "start" -> {
                            event.put("parentChatMsgId", questionId);
                            event.put("chatMessageId", answerId);
                            yield Flux.just(event);
                        }
                        case "end" -> ended.compareAndSet(false, true) ? Flux.just(onEnd.apply(event)) : Flux.empty();
                        default -> {
                            appendText(event, partial);
                            yield Flux.just(event);
                        }
                    };
                })
                .concatWith(Flux.defer(() -> {
                    if (stoppedEarly.get()) {
                        savePartial.run();
                    }
                    return Flux.empty();
                }))
                .doOnCancel(savePartial);
    }

    private static void appendText(Map<String, Object> event, StringBuilder partial) {
        if ("content_block_delta".equals(event.get("type")) && event.get("delta") instanceof Map<?, ?> delta
                && "text_delta".equals(delta.get("type")) && delta.get("text") != null) {
            partial.append(delta.get("text"));
        }
    }

    /** JSON 이 아닌 조각(빈 줄 등)은 null. */
    private Map<String, Object> parse(String chunk) {
        if (chunk == null || chunk.isBlank()) {
            return null;
        }
        try {
            return mapper.readValue(chunk, MAP);
        } catch (JacksonException e) {
            return null;
        }
    }
}
