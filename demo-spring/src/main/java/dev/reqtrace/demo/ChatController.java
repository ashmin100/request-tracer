package dev.reqtrace.demo;

import java.io.IOException;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import org.springframework.http.HttpStatus;
import org.springframework.http.ResponseEntity;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestHeader;
import org.springframework.web.bind.annotation.RestController;
import org.springframework.web.servlet.mvc.method.annotation.StreamingResponseBody;

/**
 * 시연 브라우저의 질문을 받아 인증 흉내(DB 조회 1번)를 하고 AI 서버 채팅 경로로 넘긴 뒤,
 * AI 서버의 SSE 응답을 바이트 그대로 중계한다. traceparent 는 Java agent 가 붙인다.
 */
@RestController
public class ChatController {

    private static final long SLOW_DB_MS = 1000;

    private final JdbcTemplate jdbc;
    private final DemoSettings settings;
    private final AiRelay ai;

    public ChatController(JdbcTemplate jdbc, DemoSettings settings, AiRelay ai) {
        this.jdbc = jdbc;
        this.settings = settings;
        this.ai = ai;
    }

    /**
     * 브라우저가 보내는 본문. attachments 는 첨부 목록에 있는 이름(attachment 는 하나만 고르던 예전 형식),
     * chatroomId·history 는 「이어서 대화」일 때만 온다. 켬/끔 값이 없으면 끔이다.
     */
    public record ChatInput(String question, String attachment, List<String> attachments,
                            Boolean webSearch, Boolean deepResearch, Boolean memory,
                            List<String> docsbotIds, String chatroomId, List<Bodies.Turn> history) {
    }

    private record DemoUser(long accountId, long domainId) {
    }

    @PostMapping("/api/chat")
    public ResponseEntity<StreamingResponseBody> chat(
            @RequestBody ChatInput input,
            @RequestHeader(value = "X-Fault", required = false) String fault) throws IOException, InterruptedException {
        if (Bodies.blank(input.question())) {
            return AiRelay.error(HttpStatus.BAD_REQUEST, "question 이 비어 있습니다");
        }
        List<String> fileIds = new ArrayList<>();
        List<Map<String, String>> fileMetas = new ArrayList<>();
        for (String attachment : requestedAttachments(input)) {
            String fileId = resolveAttachment(attachment);
            if (fileId == null) {
                return AiRelay.error(HttpStatus.BAD_REQUEST, "첨부 목록에 없는 파일입니다");
            }
            fileIds.add(fileId);
            fileMetas.add(fileMeta(attachment, fileId));
        }
        List<String> docsbotIds = input.docsbotIds() == null ? List.of() : input.docsbotIds();
        if (!settings.docsbotIds().containsAll(docsbotIds)) {
            return AiRelay.error(HttpStatus.BAD_REQUEST, "문서함 목록에 없는 id 입니다");
        }
        String chatroomId = Bodies.chatroomId(input.chatroomId());
        List<Map<String, String>> messages = Bodies.messages(input.history(), input.question());
        if (chatroomId == null || messages == null) {
            return AiRelay.error(HttpStatus.BAD_REQUEST, "채팅방 id 또는 이전 대화 형식이 맞지 않습니다");
        }
        DemoUser user = findUser("slow_db".equals(fault) ? SLOW_DB_MS : 0);

        Map<String, Object> body = new LinkedHashMap<>();
        body.put("messages", withFiles(messages, fileMetas));
        Bodies.putModel(body, settings);
        body.put("provider", settings.provider());
        body.put("account_id", user.accountId());
        body.put("domain_id", user.domainId());
        body.put("chatroom_id", chatroomId);
        body.put("file_server_url", settings.fileServerUrl());
        Bodies.putEs(body, settings);
        Bodies.putEmbedding(body, settings);
        Bodies.putIfSet(body, "file_server_token", settings.fileServerToken());
        if (!fileIds.isEmpty()) {
            body.put("file_id", fileIds);
        }
        if (!settings.skills().isEmpty()) {
            body.put("skills", settings.skills());
        }
        if (Boolean.TRUE.equals(input.webSearch())) {
            body.put("use_web_search", true);
            Map<String, Object> webSearch = new LinkedHashMap<>();
            webSearch.put("engine", settings.webSearchEngine());
            Bodies.putIfSet(webSearch, "search_api_key", settings.searchApiKey());
            body.put("web_search_param", webSearch);
        }
        if (Boolean.TRUE.equals(input.deepResearch())) {
            body.put("use_deep_research", true);
        }
        if (Boolean.TRUE.equals(input.memory())) {
            Map<String, Object> mem = new LinkedHashMap<>();
            mem.put("mem_search", true);
            mem.put("manage_memory", settings.memoryManage());
            Bodies.putIfSet(mem, "chatroom_link_url", settings.chatroomLinkUrl());
            body.put("mem_params", mem);
        }
        if (!docsbotIds.isEmpty()) {
            body.put("docsbot_ids", docsbotIds);
            Bodies.putIfSet(body, "docsbot_es_index", settings.docsbotEsIndex());
        }
        return ai.stream(settings.aiChatPath(), body, fault);
    }

    /** attachments 와 attachment 를 합친다. 화면이 두 형식을 같이 보내므로 겹치는 이름은 한 번만. */
    private static java.util.Set<String> requestedAttachments(ChatInput input) {
        java.util.Set<String> names = new java.util.LinkedHashSet<>();
        if (input.attachments() != null) {
            names.addAll(input.attachments());
        }
        if (!Bodies.blank(input.attachment())) {
            names.add(input.attachment());
        }
        return names;
    }

    private DemoUser findUser(long sleepMs) {
        return jdbc.queryForObject(
                "SELECT account_id, domain_id FROM demo_user WHERE user_key = ? AND SLEEP_MS(?) = 0",
                (rs, i) -> new DemoUser(rs.getLong("account_id"), rs.getLong("domain_id")),
                "demo", sleepMs);
    }

    /**
     * 브라우저가 고른 첨부를 file_id 로 바꾼다. DEMO_REAL_FILES 의 표시 이름·file_id,
     * demo-files/ 바로 아래 파일 이름만 받고, 그 밖의 값은 null.
     */
    /** AI 서버는 첨부 목록을 file_id 가 아니라 사용자 메시지의 metadata.files 에서 만든다(실제 Spring 과 같은 모양). */
    private static Map<String, String> fileMeta(String name, String fileId) {
        String filename = name.equals(fileId) ? fileId : name;
        int dot = filename.lastIndexOf('.');
        String ext = dot > 0 ? filename.substring(dot + 1).toLowerCase() : "";
        return Map.of("id", fileId, "filename", filename, "fileExt", ext);
    }

    /** 마지막 사용자 메시지에 이번 턴 첨부를 metadata.files 로 붙인다. */
    private static List<Map<String, Object>> withFiles(List<Map<String, String>> messages,
                                                       List<Map<String, String>> fileMetas) {
        List<Map<String, Object>> out = new ArrayList<>();
        for (Map<String, String> m : messages) {
            out.add(new LinkedHashMap<>(m));
        }
        if (!fileMetas.isEmpty()) {
            out.get(out.size() - 1).put("metadata", Map.of("files", fileMetas));
        }
        return out;
    }

    private String resolveAttachment(String attachment) {
        if (Bodies.blank(attachment)) {
            return null;
        }
        Map<String, String> realFiles = settings.realFiles();
        if (realFiles.containsKey(attachment)) {
            return realFiles.get(attachment);
        }
        if (realFiles.containsValue(attachment)) {
            return attachment;
        }
        Path root = Path.of(settings.filesDir()).toAbsolutePath().normalize();
        Path file = root.resolve(attachment).normalize();
        if (root.equals(file.getParent()) && Files.isRegularFile(file)) {
            return attachment;
        }
        return null;
    }
}
