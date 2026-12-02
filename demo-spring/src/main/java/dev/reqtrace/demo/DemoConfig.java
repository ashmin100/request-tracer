package dev.reqtrace.demo;

import org.springframework.boot.ApplicationRunner;
import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Configuration;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.web.servlet.config.annotation.CorsRegistry;
import org.springframework.web.servlet.config.annotation.WebMvcConfigurer;

@Configuration
public class DemoConfig implements WebMvcConfigurer {

    /** 시연 브라우저(8103)에서 오는 요청. traceparent·tracestate 를 받아야 브라우저 trace 와 이어진다. */
    @Override
    public void addCorsMappings(CorsRegistry registry) {
        registry.addMapping("/api/**")
                .allowedOrigins("http://127.0.0.1:8103", "http://localhost:8103")
                .allowedMethods("GET", "POST")
                .allowedHeaders("Content-Type", "X-Fault", "traceparent", "tracestate");
    }

    /** 인증 흉내용 사용자 1명. 계정·도메인 번호는 AI 서버로 넘길 값이라 환경 변수로 받는다. */
    @Bean
    ApplicationRunner seedDemoUser(JdbcTemplate jdbc, DemoSettings settings) {
        return args -> jdbc.update(
                "MERGE INTO demo_user (user_key, account_id, domain_id) KEY (user_key) VALUES (?, ?, ?)",
                "demo", settings.accountId(), settings.domainId());
    }
}
