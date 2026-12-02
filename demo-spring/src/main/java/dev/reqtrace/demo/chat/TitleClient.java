package dev.reqtrace.demo.chat;

import dev.reqtrace.demo.DemoSettings;
import dev.reqtrace.demo.data.AiModel;
import java.time.Duration;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import org.springframework.http.HttpHeaders;
import org.springframework.http.MediaType;
import org.springframework.http.client.SimpleClientHttpRequestFactory;
import org.springframework.stereotype.Component;
import org.springframework.web.client.RestClient;

/** 채팅방 제목 생성. 동기 호출이라 RestClient(HttpURLConnection)를 쓴다. */
@Component
public class TitleClient {

    static final String TITLE_PATH = "/api/chat/chattitle-generate";

    private final RestClient client;
    private final DemoSettings settings;
    private final ServerToken serverToken;

    public TitleClient(DemoSettings settings, ServerToken serverToken) {
        SimpleClientHttpRequestFactory factory = new SimpleClientHttpRequestFactory();
        factory.setConnectTimeout(Duration.ofSeconds(30));
        factory.setReadTimeout(Duration.ofSeconds(30));
        this.client = RestClient.builder().requestFactory(factory).build();
        this.settings = settings;
        this.serverToken = serverToken;
    }

    /** 만든 제목. AI 서버가 실패로 답하면 null. */
    public String generate(String baseUrl, String question, String answer, AiModel model, long accountId, long domainId) {
        Map<String, Object> body = new LinkedHashMap<>();
        body.put("messages", List.of(
                Map.of("role", "user", "content", question),
                Map.of("role", "assistant", "content", answer)));
        AiRequestBody.putModel(body, model, null, settings.localModelUrl());
        body.put("account_id", accountId);
        body.put("domain_id", domainId);
        AiRequestBody.putIfSet(body, "file_server_token", settings.fileServerToken());
        String authorization = serverToken.authorization();
        Map<?, ?> response = client.post()
                .uri(baseUrl + TITLE_PATH)
                .headers(h -> {
                    if (authorization != null) {
                        h.set(HttpHeaders.AUTHORIZATION, authorization);
                    }
                })
                .contentType(MediaType.APPLICATION_JSON)
                .accept(MediaType.APPLICATION_JSON)
                .body(body)
                .retrieve()
                .body(Map.class);
        if (response == null || !Boolean.TRUE.equals(response.get("success")) || response.get("answer") == null) {
            return null;
        }
        return response.get("answer").toString();
    }
}
