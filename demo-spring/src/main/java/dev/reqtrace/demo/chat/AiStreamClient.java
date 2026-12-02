package dev.reqtrace.demo.chat;

import io.netty.channel.ChannelOption;
import java.time.Duration;
import org.springframework.http.HttpHeaders;
import org.springframework.http.MediaType;
import org.springframework.http.client.reactive.ReactorClientHttpConnector;
import org.springframework.stereotype.Component;
import org.springframework.web.reactive.function.client.WebClient;
import reactor.core.publisher.Flux;
import reactor.netty.http.client.HttpClient;
import reactor.netty.resources.ConnectionProvider;

/**
 * AI 서버 스트림 호출(WebClient, Reactor Netty). 연결 풀 하나를 두고 호출마다 주소만 바꿔 쓴다.
 * SSE 면 이벤트마다 data 문자열 하나, JSON 이면 본문 전체가 한 조각이다.
 * traceparent 는 Java agent 가 붙인다. X-Fault 는 원인 재현 스위치라 그대로 넘긴다.
 */
@Component
public class AiStreamClient {

    /** 첫 토큰 없음 재현이 130초를 넘기므로 넉넉히 둔다. */
    private static final Duration RESPONSE_TIMEOUT = Duration.ofSeconds(600);

    /** 연결 풀 최대 20. 공용 컨테이너에서 도는 시연이라 일부러 작게 둔다. */
    private static final int MAX_CONNECTIONS = 20;

    private final WebClient client = WebClient.builder()
            .clientConnector(new ReactorClientHttpConnector(HttpClient
                    .create(ConnectionProvider.builder("ai-pool").maxConnections(MAX_CONNECTIONS).build())
                    .option(ChannelOption.CONNECT_TIMEOUT_MILLIS, 10_000)
                    .responseTimeout(RESPONSE_TIMEOUT)))
            .build();

    /** body 는 이미 JSON 문자열로 만든 본문이다. */
    public Flux<String> post(String baseUrl, String path, String body, String authorization, String fault) {
        return client.mutate().baseUrl(baseUrl).build()
                .post()
                .uri(path)
                .contentType(MediaType.APPLICATION_JSON)
                .accept(MediaType.TEXT_EVENT_STREAM)
                .headers(h -> {
                    if (authorization != null) {
                        h.set(HttpHeaders.AUTHORIZATION, authorization);
                    }
                    if (fault != null && !fault.isBlank()) {
                        h.set("X-Fault", fault);
                    }
                })
                .bodyValue(body)
                .retrieve()
                .bodyToFlux(String.class);
    }
}
