package dev.reqtrace.demo.chat;

import dev.reqtrace.demo.DemoSettings;
import io.opentelemetry.instrumentation.annotations.WithSpan;
import org.springframework.stereotype.Component;

/**
 * AI 서버로 보내는 Authorization 값. 시연은 서버 토큰을 서명하지 않고, 실행할 때 입력한 값(AI_AUTHORIZATION)을 그대로 쓴다.
 * 비어 있으면 헤더를 붙이지 않는다.
 */
@Component
public class ServerToken {

    private final DemoSettings settings;

    public ServerToken(DemoSettings settings) {
        this.settings = settings;
    }

    @WithSpan("chat.server_token")
    public String authorization() {
        return settings.aiAuthorization();
    }
}
