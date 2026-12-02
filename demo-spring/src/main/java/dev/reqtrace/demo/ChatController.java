package dev.reqtrace.demo;

import com.fasterxml.jackson.databind.ObjectMapper;
import java.io.IOException;
import java.io.InputStream;
import java.io.OutputStream;
import java.net.URI;
import java.net.http.HttpClient;
import java.net.http.HttpRequest;
import java.net.http.HttpResponse;
import java.nio.file.Files;
import java.nio.file.Path;
import java.time.Duration;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.UUID;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.http.HttpHeaders;
import org.springframework.http.HttpStatus;
import org.springframework.http.MediaType;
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

    private static final Logger log = LoggerFactory.getLogger(ChatController.class);
    private static final long SLOW_DB_MS = 1000;

    private final JdbcTemplate jdbc;
    private final DemoSettings settings;
    private final ObjectMapper mapper;
    private final HttpClient http = HttpClient.newBuilder()
            .connectTimeout(Duration.ofSeconds(5))
            .version(HttpClient.Version.HTTP_1_1)
            .build();

    public ChatController(JdbcTemplate jdbc, DemoSettings settings, ObjectMapper mapper) {
        this.jdbc = jdbc;
        this.settings = settings;
        this.mapper = mapper;
    }

    /** 브라우저가 보내는 본문. attachment 는 demo-files 안의 파일 이름(없으면 null). */
    public record ChatInput(String question, String attachment) {
    }

    private record DemoUser(long accountId, long domainId) {
    }

    @PostMapping("/api/chat")
    public ResponseEntity<StreamingResponseBody> chat(
            @RequestBody ChatInput input,
            @RequestHeader(value = "X-Fault", required = false) String fault) throws IOException, InterruptedException {
        if (input.question() == null || input.question().isBlank()) {
            return error(HttpStatus.BAD_REQUEST, "question 이 비어 있습니다");
        }
        String fileId = null;
        if (input.attachment() != null && !input.attachment().isBlank()) {
            fileId = resolveAttachment(input.attachment());
            if (fileId == null) {
                return error(HttpStatus.BAD_REQUEST, "첨부 목록에 없는 파일입니다");
            }
        }
        DemoUser user = findUser("slow_db".equals(fault) ? SLOW_DB_MS : 0);

        HttpRequest.Builder upstream = HttpRequest.newBuilder(URI.create(settings.aiServerUrl() + settings.aiChatPath()))
                .header("Content-Type", "application/json")
                .header("Accept", "text/event-stream")
                .POST(HttpRequest.BodyPublishers.ofByteArray(mapper.writeValueAsBytes(buildAiRequest(input, user, fileId))));
        if (fault != null && !fault.isBlank()) {
            upstream.header("X-Fault", fault);
        }
        if (settings.aiAuthorization() != null) {
            upstream.header("Authorization", settings.aiAuthorization());
        }

        HttpResponse<InputStream> response;
        try {
            response = http.send(upstream.build(), HttpResponse.BodyHandlers.ofInputStream());
        } catch (IOException e) {
            log.warn("AI 서버 연결 실패: {}", e.toString());
            return error(HttpStatus.BAD_GATEWAY, "AI 서버에 연결하지 못했습니다");
        }

        String contentType = response.headers().firstValue("Content-Type").orElse(MediaType.TEXT_EVENT_STREAM_VALUE);
        StreamingResponseBody body = out -> relay(response.body(), out);
        return ResponseEntity.status(response.statusCode())
                .header(HttpHeaders.CONTENT_TYPE, contentType)
                .header(HttpHeaders.CACHE_CONTROL, "no-cache")
                .header("X-Accel-Buffering", "no")
                .body(body);
    }

    /**
     * 브라우저가 고른 첨부를 file_id 로 바꾼다. DEMO_REAL_FILES 의 표시 이름·file_id,
     * demo-files/ 바로 아래 파일 이름만 받고, 그 밖의 값은 null.
     */
    private String resolveAttachment(String attachment) {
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

    private DemoUser findUser(long sleepMs) {
        return jdbc.queryForObject(
                "SELECT account_id, domain_id FROM demo_user WHERE user_key = ? AND SLEEP_MS(?) = 0",
                (rs, i) -> new DemoUser(rs.getLong("account_id"), rs.getLong("domain_id")),
                "demo", sleepMs);
    }

    /** AI 서버 채팅 요청 본문. 연결 정보는 환경 변수 값이고, 비어 있으면 넣지 않아 AI 서버 기본값을 쓴다. */
    private Map<String, Object> buildAiRequest(ChatInput input, DemoUser user, String fileId) {
        Map<String, Object> body = new LinkedHashMap<>();
        body.put("messages", List.of(Map.of("role", "user", "content", input.question())));
        body.put("model", settings.model());
        body.put("model_classification", settings.modelClassification());
        body.put("provider", settings.provider());
        body.put("account_id", user.accountId());
        body.put("domain_id", user.domainId());
        body.put("chatroom_id", "demo-" + UUID.randomUUID());
        body.put("file_server_url", settings.fileServerUrl());
        putIfSet(body, "local_model_url", settings.localModelUrl());
        putIfSet(body, "es_server_url", settings.esServerUrl());
        putIfSet(body, "es_user", settings.esUser());
        putIfSet(body, "es_password", settings.esPassword());
        putIfSet(body, "file_server_token", settings.fileServerToken());
        if (fileId != null) {
            body.put("file_id", List.of(fileId));
        }
        if (!settings.skills().isEmpty()) {
            body.put("skills", settings.skills());
        }
        return body;
    }

    private static void putIfSet(Map<String, Object> body, String key, String value) {
        if (value != null) {
            body.put(key, value);
        }
    }

    /** 받은 조각을 곧바로 내보낸다. 브라우저가 끊으면 쓰기 예외가 나고, AI 서버 쪽 연결도 닫는다. */
    private static void relay(InputStream in, OutputStream out) throws IOException {
        try (in) {
            byte[] buf = new byte[8192];
            int n;
            while ((n = in.read(buf)) != -1) {
                out.write(buf, 0, n);
                out.flush();
            }
        }
    }

    private static ResponseEntity<StreamingResponseBody> error(HttpStatus status, String message) {
        byte[] json = ("{\"error\":\"" + message + "\"}").getBytes(java.nio.charset.StandardCharsets.UTF_8);
        return ResponseEntity.status(status)
                .contentType(MediaType.APPLICATION_JSON)
                .body(out -> out.write(json));
    }
}
