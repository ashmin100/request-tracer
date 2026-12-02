package dev.reqtrace.demo;

import java.io.IOException;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.Map;
import java.util.concurrent.Executor;
import java.util.concurrent.ThreadPoolExecutor;
import java.util.stream.Stream;
import org.springframework.boot.ApplicationRunner;
import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Configuration;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.scheduling.concurrent.ThreadPoolTaskExecutor;
import org.springframework.web.servlet.config.annotation.AsyncSupportConfigurer;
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
                .allowedHeaders("Content-Type", "Authorization", "X-Fault", "traceparent", "tracestate");
    }

    /**
     * StreamingResponseBody 중계(문서함 챗·제목 생성 등)를 돌리는 스레드. 아래 실행기 빈을 두면 Boot 기본 실행기가 빠지므로
     * 직접 정한다.
     */
    @Override
    public void configureAsyncSupport(AsyncSupportConfigurer configurer) {
        ThreadPoolTaskExecutor executor = executor("mvc-async-", 16, 16, Integer.MAX_VALUE);
        executor.initialize();
        configurer.setTaskExecutor(executor);
    }

    /** 채팅 저장·제목 생성·질문 기록. 대기열이 차면 부른 스레드가 직접 돈다. */
    @Bean
    Executor chatTaskExecutor() {
        ThreadPoolTaskExecutor executor = executor("chat-task-", 4, 8, 100);
        executor.setRejectedExecutionHandler(new ThreadPoolExecutor.CallerRunsPolicy());
        executor.initialize();
        return executor;
    }

    /** 사용량 갱신. 채팅 저장과 스레드를 다투지 않게 따로 둔다. */
    @Bean
    Executor quotaTaskExecutor() {
        ThreadPoolTaskExecutor executor = executor("quota-task-", 2, 4, 200);
        executor.initialize();
        return executor;
    }

    private static ThreadPoolTaskExecutor executor(String prefix, int core, int max, int queue) {
        ThreadPoolTaskExecutor executor = new ThreadPoolTaskExecutor();
        executor.setThreadNamePrefix(prefix);
        executor.setCorePoolSize(core);
        executor.setMaxPoolSize(max);
        executor.setQueueCapacity(queue);
        return executor;
    }

    /**
     * 시연 계정·모델·정책·설정·서버 주소·첨부 목록을 넣는다. 값은 DemoSettings(환경 변수)에서 온다.
     * 비밀 값(토큰·비밀번호·API 키)은 표에 넣지 않고 요청을 만들 때 DemoSettings 에서 바로 읽는다.
     */
    @Bean
    ApplicationRunner seedDemoData(JdbcTemplate jdbc, DemoSettings s) {
        return args -> {
            long domain = s.domainId();
            jdbc.update("MERGE INTO domains (id, name) KEY (id) VALUES (?, ?)", domain, "demo");
            jdbc.update("MERGE INTO accounts (id, domain_id, user_type, display_name, mem_search, mem_manage) KEY (id) "
                    + "VALUES (?, ?, 'user', NULL, FALSE, ?)", s.accountId(), domain, s.memoryManage());
            jdbc.update("MERGE INTO ai_models (id, name, classification, is_default) KEY (id) VALUES ('default', ?, ?, TRUE)",
                    s.model(), s.modelClassification());
            seedServer(jdbc, 1, "AI", s.aiServerUrl());
            seedServer(jdbc, 2, "LLM", s.localModelUrl());
            seedServer(jdbc, 3, "EMBEDDING", s.localEmbeddingUrl());
            seedServer(jdbc, 4, "WEB", s.chatroomLinkUrl());
            jdbc.update("MERGE INTO token_quotas (account_id, monthly_limit, used) KEY (account_id) VALUES (?, ?, 0)",
                    s.accountId(), 1_000_000_000L);

            Map<String, String> policies = Map.of(
                    "block_word_filter", "true",
                    "block_words", s.blockWords(),
                    "block_word_question_message", "질문에 금지어가 있어 답하지 않습니다.",
                    "block_word_answer_message", "답에 금지어가 있어 보여 주지 않습니다.",
                    "pii_mask", "true");
            policies.forEach((name, value) -> jdbc.update(
                    "INSERT INTO compliance_policies (domain_id, name, policy_value) VALUES (?, ?, ?)", domain, name, value));

            Map<String, String> prefs = new java.util.LinkedHashMap<>();
            prefs.put("embedded_model", s.embeddedModel());
            prefs.put("embedded_model_classification", s.embeddedModelClassification());
            prefs.put("web_search_engine", s.webSearchEngine());
            prefs.put("docsbot_es_index", s.docsbotEsIndex());
            prefs.put("org_instruction", null);
            prefs.put("pii_mask_scope", "external");
            prefs.forEach((name, value) -> jdbc.update(
                    "INSERT INTO system_preferences (domain_id, name, pref_value) VALUES (?, ?, ?)", domain, name, value));

            seedFiles(jdbc, s);
        };
    }

    /** 서버 주소표. 주소가 없으면 행을 넣지 않아 요청에 그 주소가 빠진다(null). */
    private static void seedServer(JdbcTemplate jdbc, long id, String type, String baseUrl) {
        if (baseUrl != null) {
            jdbc.update("MERGE INTO servers (id, server_type, base_url) KEY (id) VALUES (?, ?, ?)", id, type, baseUrl);
        }
    }

    /** 첨부 목록: DEMO_REAL_FILES 가 있으면 그것만, 없으면 demo-files/ 바로 아래 파일. */
    private static void seedFiles(JdbcTemplate jdbc, DemoSettings s) throws IOException {
        String sql = "MERGE INTO chat_files (id, domain_id, filename, file_ext, file_size, reg_date) KEY (id) "
                + "VALUES (?, ?, ?, ?, ?, CURRENT_TIMESTAMP)";
        if (!s.realFiles().isEmpty()) {
            s.realFiles().forEach((name, id) -> jdbc.update(sql, id, s.domainId(), name, ext(name), 0L));
            return;
        }
        Path root = Path.of(s.filesDir()).toAbsolutePath().normalize();
        if (!Files.isDirectory(root)) {
            return;
        }
        try (Stream<Path> files = Files.list(root)) {
            for (Path p : files.filter(Files::isRegularFile).toList()) {
                String name = p.getFileName().toString();
                if (!name.startsWith(".")) {
                    jdbc.update(sql, name, s.domainId(), name, ext(name), Files.size(p));
                }
            }
        }
    }

    private static String ext(String name) {
        int dot = name.lastIndexOf('.');
        return dot > 0 ? name.substring(dot + 1).toLowerCase() : "";
    }
}
