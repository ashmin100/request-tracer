package dev.reqtrace.demo;

import com.fasterxml.jackson.databind.ObjectMapper;
import java.io.IOException;
import java.io.InputStream;
import java.io.OutputStream;
import java.net.URI;
import java.net.http.HttpClient;
import java.net.http.HttpRequest;
import java.net.http.HttpResponse;
import java.nio.charset.StandardCharsets;
import java.time.Duration;
import java.util.Map;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.http.HttpHeaders;
import org.springframework.http.HttpStatus;
import org.springframework.http.MediaType;
import org.springframework.http.ResponseEntity;
import org.springframework.stereotype.Component;
import org.springframework.web.servlet.mvc.method.annotation.StreamingResponseBody;

/**
 * AI 서버 호출. 본문을 JSON 으로 보내고 응답 상태·본문을 그대로 돌려준다.
 * Authorization 은 AI_AUTHORIZATION 이 있을 때만, traceparent 는 Java agent 가 붙인다.
 */
@Component
public class AiRelay {

    private static final Logger log = LoggerFactory.getLogger(AiRelay.class);

    private final DemoSettings settings;
    private final ObjectMapper mapper;
    private final HttpClient http = HttpClient.newBuilder()
            .connectTimeout(Duration.ofSeconds(5))
            .version(HttpClient.Version.HTTP_1_1)
            .build();

    public AiRelay(DemoSettings settings, ObjectMapper mapper) {
        this.settings = settings;
        this.mapper = mapper;
    }

    /** SSE 응답을 받은 조각대로 바로 내보낸다. */
    public ResponseEntity<StreamingResponseBody> stream(String path, Map<String, Object> body, String fault)
            throws IOException, InterruptedException {
        HttpRequest.Builder request = request(path, body).header("Accept", "text/event-stream");
        if (fault != null && !fault.isBlank()) {
            request.header("X-Fault", fault);
        }
        HttpResponse<InputStream> response;
        try {
            response = http.send(request.build(), HttpResponse.BodyHandlers.ofInputStream());
        } catch (IOException e) {
            log.warn("AI 서버 연결 실패 {}: {}", path, e.toString());
            return error(HttpStatus.BAD_GATEWAY, "AI 서버에 연결하지 못했습니다");
        }
        String contentType = response.headers().firstValue("Content-Type").orElse(MediaType.TEXT_EVENT_STREAM_VALUE);
        StreamingResponseBody out = sink -> relay(response.body(), sink);
        return ResponseEntity.status(response.statusCode())
                .header(HttpHeaders.CONTENT_TYPE, contentType)
                .header(HttpHeaders.CACHE_CONTROL, "no-cache")
                .header("X-Accel-Buffering", "no")
                .body(out);
    }

    /** JSON 응답을 한 번에 받아 돌려준다. */
    public ResponseEntity<StreamingResponseBody> json(String path, Map<String, Object> body, Duration timeout)
            throws IOException, InterruptedException {
        HttpResponse<byte[]> response;
        try {
            response = http.send(request(path, body).timeout(timeout).build(), HttpResponse.BodyHandlers.ofByteArray());
        } catch (IOException e) {
            log.warn("AI 서버 연결 실패 {}: {}", path, e.toString());
            return error(HttpStatus.BAD_GATEWAY, "AI 서버에 연결하지 못했습니다");
        }
        byte[] bytes = response.body();
        return ResponseEntity.status(response.statusCode())
                .header(HttpHeaders.CONTENT_TYPE,
                        response.headers().firstValue("Content-Type").orElse(MediaType.APPLICATION_JSON_VALUE))
                .body(out -> out.write(bytes));
    }

    public static ResponseEntity<StreamingResponseBody> error(HttpStatus status, String message) {
        byte[] json = ("{\"error\":\"" + message + "\"}").getBytes(StandardCharsets.UTF_8);
        return ResponseEntity.status(status)
                .contentType(MediaType.APPLICATION_JSON)
                .body(out -> out.write(json));
    }

    private HttpRequest.Builder request(String path, Map<String, Object> body) throws IOException {
        HttpRequest.Builder request = HttpRequest.newBuilder(URI.create(settings.aiServerUrl() + path))
                .header("Content-Type", "application/json")
                .POST(HttpRequest.BodyPublishers.ofByteArray(mapper.writeValueAsBytes(body)));
        if (settings.aiAuthorization() != null) {
            request.header("Authorization", settings.aiAuthorization());
        }
        return request;
    }

    /** 브라우저가 끊으면 쓰기 예외가 나고, AI 서버 쪽 연결도 닫는다. */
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
}
