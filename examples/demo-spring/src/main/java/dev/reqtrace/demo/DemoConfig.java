package dev.reqtrace.demo;

import dev.reqtrace.demo.data.AiModel;
import dev.reqtrace.demo.data.ChatFile;
import dev.reqtrace.demo.data.ChatFileRepository;
import dev.reqtrace.demo.data.ChatMessage;
import dev.reqtrace.demo.data.ChatMessageLog;
import dev.reqtrace.demo.data.ChatRoom;
import dev.reqtrace.demo.data.Server;
import dev.reqtrace.demo.data.TokenUsage;
import java.io.IOException;
import java.net.URI;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.List;
import java.util.Map;
import java.util.concurrent.Executor;
import java.util.concurrent.ThreadPoolExecutor;
import java.util.stream.Stream;
import org.springframework.boot.ApplicationRunner;
import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Configuration;
import org.springframework.data.elasticsearch.core.ElasticsearchOperations;
import org.springframework.data.elasticsearch.core.IndexOperations;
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
     * 시연 계정·모델·정책·설정·서버 주소·한도를 H2 에, 첨부 목록을 ES 에 넣는다. 값은 DemoSettings(환경 변수)에서 온다.
     * 비밀 값(토큰·비밀번호·API 키)은 표에 넣지 않고 요청을 만들 때 DemoSettings 에서 바로 읽는다.
     */
    @Bean
    ApplicationRunner seedDemoData(JdbcTemplate jdbc, ElasticsearchOperations es, ChatFileRepository files,
                                   DemoSettings s) {
        return args -> {
            long domain = s.domainId();
            jdbc.update("MERGE INTO Domain (id, domainName) KEY (id) VALUES (?, ?)", domain, "demo");
            jdbc.update("MERGE INTO Account (id, domain_id, userType, userName) KEY (id) VALUES (?, ?, 'user', NULL)",
                    s.accountId(), domain);
            jdbc.update("MERGE INTO accountsettings (account_id, memoryEnabled, memorySearchEnabled, memorySaveEnabled) "
                    + "KEY (account_id) VALUES (?, TRUE, FALSE, ?)", s.accountId(), s.memoryManage());
            jdbc.update("MERGE INTO AiModel (id, modelName, modelClassification) KEY (id) VALUES (?, ?, ?)",
                    AiModel.DEFAULT_ID, s.model(), s.modelClassification());
            jdbc.update("MERGE INTO AiModelSpec (id, aiModel_id) KEY (id) VALUES (1, ?)", AiModel.DEFAULT_ID);
            seedServer(jdbc, 1, "AI", s.aiServerUrl());
            seedServer(jdbc, 2, "LLM", s.localModelUrl());
            seedServer(jdbc, 3, "EMBEDDING", s.localEmbeddingUrl());
            seedServer(jdbc, 4, "WEB", s.chatroomLinkUrl());
            jdbc.update("MERGE INTO TokenLimitPerTarget (id, domain_id, target_id, targetType, limitQuota) KEY (id) "
                    + "VALUES (1, ?, ?, 'user', ?)", domain, s.accountId(), 1_000_000_000L);

            Map<String, String> policies = Map.of(
                    "block_word_filter", "true",
                    "block_words", s.blockWords(),
                    "block_word_question_message", "질문에 금지어가 있어 답하지 않습니다.",
                    "block_word_answer_message", "답에 금지어가 있어 보여 주지 않습니다.",
                    "pii_mask", "true");
            policies.forEach((name, value) -> jdbc.update(
                    "INSERT INTO CompliancePolicy (domain_id, name, value) VALUES (?, ?, ?)", domain, name, value));

            Map<String, String> prefs = new java.util.LinkedHashMap<>();
            prefs.put("embedded_model", s.embeddedModel());
            prefs.put("embedded_model_classification", s.embeddedModelClassification());
            prefs.put("web_search_engine", s.webSearchEngine());
            prefs.put("docsbot_es_index", s.docsbotEsIndex());
            prefs.put("org_instruction", null);
            prefs.put("pii_mask_scope", "external");
            prefs.forEach((name, value) -> jdbc.update(
                    "INSERT INTO SystemPreferences (domain_id, settingName, settingValue) VALUES (?, ?, ?)",
                    domain, name, value));

            createIndexes(es);
            files.saveAll(demoFiles(s));
        };
    }

    /** 시연 색인이 없으면 만든다. 이 목록 밖의 색인은 읽지도 쓰지도 않는다. */
    private static void createIndexes(ElasticsearchOperations es) {
        for (Class<?> type : List.of(ChatRoom.class, ChatMessage.class, ChatFile.class, ChatMessageLog.class,
                TokenUsage.class)) {
            IndexOperations index = es.indexOps(type);
            if (!index.exists()) {
                index.createWithMapping();
            }
        }
    }

    /** 서버 주소표. 주소가 없으면 행을 넣지 않아 요청에 그 주소가 빠진다(null). */
    private static void seedServer(JdbcTemplate jdbc, long id, String type, String baseUrl) {
        if (baseUrl != null) {
            URI uri = URI.create(baseUrl);
            String address = baseUrl.substring(uri.getScheme().length() + "://".length());
            jdbc.update("MERGE INTO Server (id, serverType, role, address, useHttps) KEY (id) VALUES (?, ?, ?, ?, ?)",
                    id, type, Server.MASTER, address, "https".equals(uri.getScheme()) ? "y" : "n");
        }
    }

    /** 첨부 목록: DEMO_REAL_FILES 가 있으면 그것만, 없으면 demo-files/ 바로 아래 파일. */
    private static List<ChatFile> demoFiles(DemoSettings s) throws IOException {
        if (!s.realFiles().isEmpty()) {
            return s.realFiles().entrySet().stream()
                    .map(e -> new ChatFile(e.getValue(), s.domainId(), e.getKey(), 0L)).toList();
        }
        Path root = Path.of(s.filesDir()).toAbsolutePath().normalize();
        if (!Files.isDirectory(root)) {
            return List.of();
        }
        List<ChatFile> out = new ArrayList<>();
        try (Stream<Path> files = Files.list(root)) {
            for (Path p : files.filter(Files::isRegularFile).toList()) {
                String name = p.getFileName().toString();
                if (!name.startsWith(".")) {
                    out.add(new ChatFile(name, s.domainId(), name, Files.size(p)));
                }
            }
        }
        return out;
    }
}
