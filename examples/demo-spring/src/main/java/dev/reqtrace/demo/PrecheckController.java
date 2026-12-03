package dev.reqtrace.demo;

import java.io.IOException;
import java.time.Duration;
import java.util.LinkedHashMap;
import java.util.Map;
import org.springframework.http.ResponseEntity;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RestController;
import org.springframework.web.servlet.mvc.method.annotation.StreamingResponseBody;

/**
 * 문서함 학습 소스를 올리기 전 검사(금지어·개인정보) 시연 경로. 브라우저가 쓴 제목·본문을 AI 서버의 사전 검사로 넘기고
 * 응답을 그대로 돌려준다. 금지어·개인정보 패턴·차단 여부는 시연 설정이다. 채팅 첨부는 이 경로를 쓰지 않는다.
 */
@RestController
public class PrecheckController {

    private static final Map<String, String> PII_PATTERNS = Map.of(
            "MOBILE_PHONE", "(?<!\\d)01[016789]-\\d{3,4}-\\d{4}(?!\\d)",
            "EMAIL", "[\\w.+-]+@[\\w-]+\\.[\\w.-]+");

    private final DemoSettings settings;
    private final AiRelay ai;

    public PrecheckController(DemoSettings settings, AiRelay ai) {
        this.settings = settings;
        this.ai = ai;
    }

    public record PrecheckInput(String title, String content) {
    }

    @PostMapping("/api/precheck")
    public ResponseEntity<StreamingResponseBody> precheck(@RequestBody PrecheckInput input)
            throws IOException, InterruptedException {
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
        return ai.json("/api/file/precheck", body, Duration.ofSeconds(30));
    }
}
