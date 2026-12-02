package dev.reqtrace.demo;

import com.fasterxml.jackson.databind.ObjectMapper;
import java.io.IOException;
import java.net.URI;
import java.net.http.HttpClient;
import java.net.http.HttpRequest;
import java.net.http.HttpResponse;
import java.nio.charset.StandardCharsets;
import java.time.Duration;
import java.util.LinkedHashMap;
import java.util.Map;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.http.HttpHeaders;
import org.springframework.http.HttpStatus;
import org.springframework.http.MediaType;
import org.springframework.http.ResponseEntity;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RestController;

/**
 * 업로드 전 검사(금지어·개인정보) 시연 경로. 브라우저가 쓴 제목·본문을 AI 서버의 사전 검사로 넘기고
 * 응답을 그대로 돌려준다. 금지어·개인정보 패턴·차단 여부는 시연 설정이다.
 */
@RestController
public class PrecheckController {

    private static final Logger log = LoggerFactory.getLogger(PrecheckController.class);
    private static final String PRECHECK_PATH = "/api/file/precheck";
    private static final Map<String, String> PII_PATTERNS = Map.of(
            "MOBILE_PHONE", "(?<!\\d)01[016789]-\\d{3,4}-\\d{4}(?!\\d)",
            "EMAIL", "[\\w.+-]+@[\\w-]+\\.[\\w.-]+");

    private final DemoSettings settings;
    private final ObjectMapper mapper;
    private final HttpClient http = HttpClient.newBuilder()
            .connectTimeout(Duration.ofSeconds(5))
            .version(HttpClient.Version.HTTP_1_1)
            .build();

    public PrecheckController(DemoSettings settings, ObjectMapper mapper) {
        this.settings = settings;
        this.mapper = mapper;
    }

    public record PrecheckInput(String title, String content) {
    }

    @PostMapping("/api/precheck")
    public ResponseEntity<byte[]> precheck(@RequestBody PrecheckInput input) throws IOException, InterruptedException {
        Map<String, Object> body = new LinkedHashMap<>();
        body.put("file_type", "write");
        body.put("write_title", input.title() == null ? "" : input.title());
        body.put("write_content", input.content());
        body.put("block_word_filter_enabled", true);
        body.put("block_word_file_upload_block", settings.precheckBlock());
        body.put("block_word_list", settings.blockWords());
        body.put("pii_leak_prevention_enabled", true);
        body.put("pii_file_upload_block", settings.precheckBlock());
        body.put("pii_patterns", PII_PATTERNS);
        body.put("account_id", settings.accountId());
        body.put("domain_id", settings.domainId());

        HttpRequest.Builder upstream = HttpRequest.newBuilder(URI.create(settings.aiServerUrl() + PRECHECK_PATH))
                .timeout(Duration.ofSeconds(30))
                .header("Content-Type", "application/json")
                .POST(HttpRequest.BodyPublishers.ofByteArray(mapper.writeValueAsBytes(body)));
        if (settings.aiAuthorization() != null) {
            upstream.header("Authorization", settings.aiAuthorization());
        }

        HttpResponse<byte[]> response;
        try {
            response = http.send(upstream.build(), HttpResponse.BodyHandlers.ofByteArray());
        } catch (IOException e) {
            log.warn("AI 서버 사전 검사 호출 실패: {}", e.toString());
            return ResponseEntity.status(HttpStatus.BAD_GATEWAY)
                    .contentType(MediaType.APPLICATION_JSON)
                    .body("{\"error\":\"AI 서버에 연결하지 못했습니다\"}".getBytes(StandardCharsets.UTF_8));
        }
        String contentType = response.headers().firstValue("Content-Type").orElse(MediaType.APPLICATION_JSON_VALUE);
        return ResponseEntity.status(response.statusCode())
                .header(HttpHeaders.CONTENT_TYPE, contentType)
                .body(response.body());
    }
}
