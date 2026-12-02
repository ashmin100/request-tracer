package dev.reqtrace.demo.chat;

import dev.reqtrace.demo.DemoSettings;
import dev.reqtrace.demo.data.Account;
import dev.reqtrace.demo.data.AccountRepository;
import dev.reqtrace.demo.data.AccountSetting;
import dev.reqtrace.demo.data.AccountSettingRepository;
import dev.reqtrace.demo.data.AiModel;
import dev.reqtrace.demo.data.AiModelSpec;
import dev.reqtrace.demo.data.AiModelSpecRepository;
import dev.reqtrace.demo.data.ChatFile;
import dev.reqtrace.demo.data.ChatMessage;
import dev.reqtrace.demo.data.ChatMessageRepository;
import dev.reqtrace.demo.data.ChatRoom;
import dev.reqtrace.demo.data.ChatRoomRepository;
import dev.reqtrace.demo.data.Server;
import dev.reqtrace.demo.data.ServerRepository;
import dev.reqtrace.demo.data.SystemPreference;
import dev.reqtrace.demo.data.SystemPreferenceRepository;
import io.opentelemetry.instrumentation.annotations.WithSpan;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.stream.Collectors;
import org.springframework.http.HttpStatus;
import org.springframework.stereotype.Component;
import org.springframework.web.server.ResponseStatusException;

/**
 * AI 서버 요청 본문을 만든다. 시스템 설정 → 계정 설정·계정 → AI 서버 주소 → 채팅방 인용(ES) → 조직 지침 → 모델 사양 →
 * (사내 모델·임베딩이면) 모델·임베딩 서버 주소 → 웹 서버 주소 순으로 읽는다.
 * 딥 리서치면 같은 본문에 단계별 모델·작업 색인을 더하고 경로를 바꾼다.
 */
@Component
public class RequestBuildStep {

    static final String TEXT_STREAM_PATH = "/api/chat/text-stream";
    static final String DEEP_RESEARCH_PATH = "/api/deep-research/unified";
    private static final List<String> SETTING_NAMES = List.of("embedded_model", "embedded_model_classification",
            "web_search_engine", "docsbot_es_index");

    public record Built(String baseUrl, String path, Map<String, Object> body) {
    }

    private final SystemPreferenceRepository preferences;
    private final AccountSettingRepository accountSettings;
    private final AccountRepository accounts;
    private final ServerRepository servers;
    private final ChatRoomRepository rooms;
    private final AiModelSpecRepository specs;
    private final ChatMessageRepository messages;
    private final DemoSettings settings;

    public RequestBuildStep(SystemPreferenceRepository preferences, AccountSettingRepository accountSettings,
                            AccountRepository accounts, ServerRepository servers, ChatRoomRepository rooms,
                            AiModelSpecRepository specs, ChatMessageRepository messages, DemoSettings settings) {
        this.preferences = preferences;
        this.accountSettings = accountSettings;
        this.accounts = accounts;
        this.servers = servers;
        this.rooms = rooms;
        this.specs = specs;
        this.messages = messages;
        this.settings = settings;
    }

    @WithSpan("chat.build_request")
    public Built build(ChatAgentRequest req, ChatRoom room, AiModel model, long accountId, long domainId,
                       HistoryStep.History history) {
        Map<String, String> prefs = prefs(domainId, SETTING_NAMES);
        AccountSetting accountSetting = accountSettings.findById(accountId).orElseThrow();
        Account account = accounts.findById(accountId).orElseThrow();
        String baseUrl = serverUrl("AI");
        if (baseUrl == null) {
            throw new ResponseStatusException(HttpStatus.SERVICE_UNAVAILABLE, "AI 서버 주소가 없습니다");
        }
        Map<String, Object> citations = citations(room);
        String orgInstruction = prefs(domainId, List.of("org_instruction")).get("org_instruction");
        AiModelSpec spec = specs.findByAiModelId(model.getId()).orElse(null);
        String embedded = prefs.get("embedded_model");
        String embeddedClass = prefs.getOrDefault("embedded_model_classification", "internal");

        Map<String, Object> body = new LinkedHashMap<>();
        if (account.getDisplayName() != null) {
            body.put("custom_info", Map.of("name", account.getDisplayName()));
        }
        Map<String, Object> mem = new LinkedHashMap<>();
        mem.put("mem_search", accountSetting.isMemSearch());
        mem.put("manage_memory", accountSetting.isMemManage());
        mem.put("chatroom_link_url", serverUrl("WEB"));
        body.put("mem_params", mem);
        body.put("skills", req.skills() != null ? req.skills() : settings.skills());
        AiRequestBody.putFiles(body, history.files().stream().map(ChatFile::getId).toList(), history.historyFileIds());
        body.put("messages", history.messages());
        body.put("account_id", accountId);
        body.put("domain_id", domainId);
        body.put("chatroom_id", room.getId());
        body.put("file_server_url", settings.fileServerUrl());
        AiRequestBody.putIfSet(body, "file_server_token", settings.fileServerToken());
        body.put("prev_citations", citations);
        body.put("last_citation_index", Citations.lastIndex(citations));
        AiRequestBody.putIfSet(body, "org_instruction", orgInstruction);
        AiRequestBody.putModel(body, model, spec,
                "internal".equals(model.getClassification()) ? serverUrl("LLM") : null);
        body.put("embedded_model_classification", embedded == null ? null : embeddedClass);
        body.put("embedded_model", embedded);
        if (embedded != null && "internal".equals(embeddedClass)) {
            body.put("local_embedding_url", serverUrl("EMBEDDING"));
        }
        body.put("es_server_url", settings.esServerUrl());
        body.put("es_user", settings.esUser());
        body.put("es_password", settings.esPassword());
        body.put("neo4j_server_url", null);
        body.put("neo4j_user", null);
        body.put("neo4j_password", null);
        AiRequestBody.putDocsbot(body, docsbotIds(req), prefs.get("docsbot_es_index"));
        AiRequestBody.putWebSearch(body, Boolean.TRUE.equals(req.useWebSearch()),
                prefs.getOrDefault("web_search_engine", "tavily"), settings.searchApiKey());

        if (!Boolean.TRUE.equals(req.useResearch())) {
            return new Built(baseUrl, TEXT_STREAM_PATH, body);
        }
        putResearch(body, req, model, domainId, prefs);
        return new Built(baseUrl, DEEP_RESEARCH_PATH, body);
    }

    private String serverUrl(String type) {
        return servers.findFirstByServerTypeAndRole(type, Server.MASTER).map(Server::getBaseUrl).orElse(null);
    }

    private List<String> docsbotIds(ChatAgentRequest req) {
        List<String> ids = req.docsBotIds() == null ? List.of() : req.docsBotIds();
        if (!settings.docsbotIds().containsAll(ids)) {
            throw new ResponseStatusException(HttpStatus.BAD_REQUEST, "문서함 목록에 없는 id 입니다");
        }
        return ids;
    }

    /**
     * 딥 리서치 단계별 모델을 모두 이번 모델로 둔다. 되묻기에 답하는 차례면 직전 답의 작업 id 로 이어 간다.
     * 끝나면 AI 서버가 web_server_url 의 완료 알림 경로로 결과를 보낸다.
     */
    private void putResearch(Map<String, Object> body, ChatAgentRequest req, AiModel model, long domainId,
                             Map<String, String> prefs) {
        if (settings.researchIndex() == null || settings.esServerUrl() == null) {
            throw new ResponseStatusException(HttpStatus.BAD_REQUEST, "DEMO_RESEARCH_INDEX·ES_SERVER_URL 설정이 없습니다");
        }
        for (String stage : List.of("summarization_model", "research_model", "compression_model", "final_report_model")) {
            body.put(stage, model.getName());
        }
        body.put("es_index_name_research", settings.researchIndex());
        AiRequestBody.putIfSet(body, "es_index_name_research_source", settings.researchSourceIndex());
        body.put("web_server_url", settings.webServerUrl());
        body.put("engine", prefs.getOrDefault("web_search_engine", "tavily"));
        AiRequestBody.putIfSet(body, "search_api_key", settings.searchApiKey());
        if (req.parentChatMsgId() != null) {
            messages.findById(req.parentChatMsgId())
                    .filter(m -> m.getDomainId() == domainId)
                    .map(ChatMessage::getResearchTaskId)
                    .ifPresent(taskId -> body.put("deep_research_task_id", taskId));
        }
        List<String> docsbotIds = req.docsBotIds() == null ? List.of() : req.docsBotIds();
        if (!docsbotIds.isEmpty()) {
            body.put("docsbotIds", docsbotIds);
            body.put("use_docsbot_search", true);
        }
    }

    private Map<String, String> prefs(long domainId, List<String> names) {
        return preferences.findByDomainIdAndNameIn(domainId, names).stream()
                .filter(p -> p.getPrefValue() != null && !p.getPrefValue().isBlank())
                .collect(Collectors.toMap(SystemPreference::getName, SystemPreference::getPrefValue, (a, b) -> a));
    }

    /** 채팅방을 다시 읽어 지금까지의 인용을 가져온다(앞 단계의 채팅방은 캐시일 수 있다). */
    private Map<String, Object> citations(ChatRoom room) {
        Map<String, Object> citations = rooms.findById(room.getId())
                .filter(r -> r.getDomainId().equals(room.getDomainId()))
                .map(ChatRoom::getCitations).orElse(null);
        return citations == null ? Map.of() : citations;
    }
}
