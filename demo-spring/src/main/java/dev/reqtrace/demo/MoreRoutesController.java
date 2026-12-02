package dev.reqtrace.demo;

import com.fasterxml.jackson.databind.JsonNode;
import java.io.IOException;
import java.time.Duration;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.regex.Pattern;
import org.springframework.http.HttpStatus;
import org.springframework.http.ResponseEntity;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RestController;
import org.springframework.web.servlet.mvc.method.annotation.StreamingResponseBody;

/**
 * 채팅 말고 다른 AI 서버 경로를 시연하는 중계: 문서함 챗, 딥 리서치, 채팅 제목 생성.
 * 학습(업로드) 경로는 공용 색인을 새로 만들 수 있어 넣지 않는다.
 */
@RestController
public class MoreRoutesController {

    private static final Pattern TASK_ID = Pattern.compile("[A-Za-z0-9_-]{1,64}");
    private static final int MAX_RESULTS = 100;

    private final DemoSettings settings;
    private final AiRelay ai;
    /** 딥 리서치 완료 알림. AI 서버가 web_server_url 로 보낸 본문을 작업 id 별로 둔다. */
    private final Map<String, JsonNode> researchResults = java.util.Collections.synchronizedMap(
            new LinkedHashMap<>(16, 0.75f, false) {
                @Override
                protected boolean removeEldestEntry(Map.Entry<String, JsonNode> eldest) {
                    return size() > MAX_RESULTS;
                }
            });

    public MoreRoutesController(DemoSettings settings, AiRelay ai) {
        this.settings = settings;
        this.ai = ai;
    }

    /** 화면이 켤 수 있는 기능. 설정이 없는 기능은 화면에서 막는다. */
    @GetMapping("/api/demo-options")
    public Map<String, Object> options() {
        return Map.of(
                "docsbotIds", settings.docsbotIds(),
                "docsbotChatReady", settings.embeddedModel() != null && settings.esServerUrl() != null,
                "deepResearchReady", settings.researchIndex() != null && settings.esServerUrl() != null);
    }

    public record DocsbotInput(String question, String docsbotId, List<Bodies.Turn> history) {
    }

    /** 문서함 챗(/api/chat/docsbot). 문서함 1개를 골라 그 학습 소스에서 답한다. SSE 를 그대로 중계한다. */
    @PostMapping("/api/docsbot-chat")
    public ResponseEntity<StreamingResponseBody> docsbotChat(@RequestBody DocsbotInput input)
            throws IOException, InterruptedException {
        if (Bodies.blank(input.question()) || !settings.docsbotIds().contains(input.docsbotId())) {
            return AiRelay.error(HttpStatus.BAD_REQUEST, "질문과 문서함 목록에 있는 문서함이 필요합니다");
        }
        if (settings.embeddedModel() == null || settings.esServerUrl() == null) {
            return AiRelay.error(HttpStatus.BAD_REQUEST, "DEMO_EMBEDDED_MODEL·ES_SERVER_URL 설정이 없습니다");
        }
        List<Map<String, String>> messages = Bodies.messages(input.history(), input.question());
        if (messages == null) {
            return AiRelay.error(HttpStatus.BAD_REQUEST, "이전 대화 형식이 맞지 않습니다");
        }
        Map<String, Object> body = new LinkedHashMap<>();
        body.put("stream", true);
        body.put("messages", messages);
        Bodies.putModel(body, settings);
        Bodies.putEmbedding(body, settings);
        Bodies.putIfSet(body, "rerank_model_url", settings.rerankModelUrl());
        body.put("domain_id", settings.domainId());
        body.put("docsBot_id", input.docsbotId());
        body.put("es_server_url", settings.esServerUrl());
        // 문서함 챗 요청 모델은 es_user·es_password 가 필수 문자열이다.
        body.put("es_user", settings.esUser() == null ? "" : settings.esUser());
        body.put("es_password", settings.esPassword() == null ? "" : settings.esPassword());
        Bodies.putIfSet(body, "es_index_name", settings.docsbotEsIndex());
        return ai.stream("/api/chat/docsbot", body, null);
    }

    /** 이어서 보낼 때(되묻기에 답할 때)는 taskId·history 가 온다. */
    public record ResearchInput(String question, String chatroomId, String taskId,
                                List<String> docsbotIds, List<Bodies.Turn> history) {
    }

    /**
     * 딥 리서치(/api/deep-research/unified). 응답은 되묻기(need_clarification) 또는 시작(investigating)이고,
     * 끝나면 AI 서버가 web_server_url 의 완료 알림 경로로 결과를 보낸다.
     * 단계별 모델을 모두 AI_MODEL 로 둔다(비우면 AI 서버 기본값인 외부 모델을 쓴다).
     */
    @PostMapping("/api/deep-research")
    public ResponseEntity<StreamingResponseBody> deepResearch(@RequestBody ResearchInput input)
            throws IOException, InterruptedException {
        if (Bodies.blank(input.question())) {
            return AiRelay.error(HttpStatus.BAD_REQUEST, "question 이 비어 있습니다");
        }
        if (settings.researchIndex() == null || settings.esServerUrl() == null) {
            return AiRelay.error(HttpStatus.BAD_REQUEST, "DEMO_RESEARCH_INDEX·ES_SERVER_URL 설정이 없습니다");
        }
        List<String> docsbotIds = input.docsbotIds() == null ? List.of() : input.docsbotIds();
        String chatroomId = Bodies.chatroomId(input.chatroomId());
        List<Map<String, String>> messages = Bodies.messages(input.history(), input.question());
        boolean badTask = input.taskId() != null && !TASK_ID.matcher(input.taskId()).matches();
        if (chatroomId == null || messages == null || badTask || !settings.docsbotIds().containsAll(docsbotIds)) {
            return AiRelay.error(HttpStatus.BAD_REQUEST, "요청 형식이 맞지 않습니다");
        }
        Map<String, Object> body = new LinkedHashMap<>();
        body.put("messages", messages);
        for (String stage : List.of("summarization_model", "research_model", "compression_model", "final_report_model")) {
            body.put(stage, settings.model());
        }
        body.put("model_classification", settings.modelClassification());
        Bodies.putIfSet(body, "local_model_url", settings.localModelUrl());
        body.put("chatroom_id", chatroomId);
        body.put("account_id", settings.accountId());
        body.put("domain_id", settings.domainId());
        Bodies.putEs(body, settings);
        Bodies.putEmbedding(body, settings);
        body.put("file_server_url", settings.fileServerUrl());
        Bodies.putIfSet(body, "file_server_token", settings.fileServerToken());
        body.put("es_index_name_research", settings.researchIndex());
        Bodies.putIfSet(body, "es_index_name_research_source", settings.researchSourceIndex());
        body.put("web_server_url", settings.webServerUrl());
        body.put("engine", settings.webSearchEngine());
        Bodies.putIfSet(body, "search_api_key", settings.searchApiKey());
        Bodies.putIfSet(body, "deep_research_task_id", input.taskId());
        if (!docsbotIds.isEmpty()) {
            body.put("docsbotIds", docsbotIds);
            body.put("use_docsbot_search", true);
        }
        return ai.json("/api/deep-research/unified", body, Duration.ofMinutes(3));
    }

    /** AI 서버의 딥 리서치 완료 알림(원래 웹 서버가 받는 경로). */
    @PostMapping("/api/chats/deep-research/response")
    public Map<String, Object> researchCallback(@RequestBody JsonNode body) {
        String taskId = body.path("deepResearchTask_id").asText("");
        if (!taskId.isEmpty()) {
            researchResults.put(taskId, body);
        }
        return Map.of("success", true);
    }

    /** 화면이 딥 리서치 완료 여부를 물을 때. 아직이면 404. */
    @GetMapping("/api/deep-research/{taskId}/result")
    public ResponseEntity<JsonNode> researchResult(@PathVariable String taskId) {
        JsonNode result = researchResults.get(taskId);
        return result == null ? ResponseEntity.notFound().build() : ResponseEntity.ok(result);
    }

    public record TitleInput(String question, String answer) {
    }

    /** 채팅 제목 생성(/api/chat/chattitle-generate). 첫 질문과 답으로 제목을 만든다. */
    @PostMapping("/api/chat-title")
    public ResponseEntity<StreamingResponseBody> chatTitle(@RequestBody TitleInput input)
            throws IOException, InterruptedException {
        if (Bodies.blank(input.question()) || Bodies.blank(input.answer())) {
            return AiRelay.error(HttpStatus.BAD_REQUEST, "질문과 답이 모두 필요합니다");
        }
        Map<String, Object> body = new LinkedHashMap<>();
        body.put("messages", List.of(
                Map.of("role", "user", "content", input.question()),
                Map.of("role", "assistant", "content", input.answer())));
        Bodies.putModel(body, settings);
        body.put("provider", settings.provider());
        body.put("account_id", settings.accountId());
        body.put("domain_id", settings.domainId());
        Bodies.putIfSet(body, "file_server_token", settings.fileServerToken());
        return ai.json("/api/chat/chattitle-generate", body, Duration.ofSeconds(60));
    }
}
