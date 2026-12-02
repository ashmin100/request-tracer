package dev.reqtrace.demo;

import java.util.ArrayList;
import java.util.List;
import java.util.Map;
import java.util.UUID;
import java.util.regex.Pattern;

/** AI 서버 요청 본문을 만들 때 여러 경로가 같이 쓰는 조각. */
final class Bodies {

    /** 브라우저가 유지하는 채팅방 id 는 이 모양만 받는다. */
    private static final Pattern CHATROOM_ID = Pattern.compile("demo-[0-9a-f-]{36}");
    private static final int MAX_HISTORY = 40;

    private Bodies() {
    }

    /** 이전 질문·답. role 은 user·assistant 만. */
    record Turn(String role, String content) {
    }

    static void putIfSet(Map<String, Object> body, String key, Object value) {
        if (value != null) {
            body.put(key, value);
        }
    }

    /** 모델 선택. 채팅·문서함·제목 생성이 같이 쓴다. */
    static void putModel(Map<String, Object> body, DemoSettings settings) {
        body.put("model", settings.model());
        body.put("model_classification", settings.modelClassification());
        putIfSet(body, "local_model_url", settings.localModelUrl());
    }

    static void putEs(Map<String, Object> body, DemoSettings settings) {
        putIfSet(body, "es_server_url", settings.esServerUrl());
        putIfSet(body, "es_user", settings.esUser());
        putIfSet(body, "es_password", settings.esPassword());
    }

    /** 임베딩 모델. DEMO_EMBEDDED_MODEL 이 없으면 넣지 않아 AI 서버 기본값을 쓴다. */
    static void putEmbedding(Map<String, Object> body, DemoSettings settings) {
        if (settings.embeddedModel() == null) {
            return;
        }
        body.put("embedded_model", settings.embeddedModel());
        body.put("embedded_model_classification", settings.embeddedModelClassification());
        putIfSet(body, "local_embedding_url", settings.localEmbeddingUrl());
    }

    /** 이전 대화 뒤에 이번 질문을 붙인다. 형식이 맞지 않으면 null. */
    static List<Map<String, String>> messages(List<Turn> history, String question) {
        List<Map<String, String>> messages = new ArrayList<>();
        if (history != null) {
            if (history.size() > MAX_HISTORY) {
                return null;
            }
            for (Turn turn : history) {
                if (turn == null || turn.content() == null
                        || !("user".equals(turn.role()) || "assistant".equals(turn.role()))) {
                    return null;
                }
                messages.add(Map.of("role", turn.role(), "content", turn.content()));
            }
        }
        messages.add(Map.of("role", "user", "content", question));
        return messages;
    }

    /** 브라우저가 보낸 채팅방 id 가 형식에 맞으면 그대로, 없으면 새로 만든다. 형식이 틀리면 null. */
    static String chatroomId(String requested) {
        if (requested == null || requested.isBlank()) {
            return "demo-" + UUID.randomUUID();
        }
        return CHATROOM_ID.matcher(requested).matches() ? requested : null;
    }

    static boolean blank(String value) {
        return value == null || value.isBlank();
    }
}
