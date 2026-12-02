package dev.reqtrace.demo;

import org.springframework.stereotype.Component;

/**
 * AI 서버로 넘기는 연결 정보. 전부 환경 변수에서 읽고, 값은 로그에 남기지 않는다.
 * 기본값은 모두 이 컨테이너 안(localhost)이다.
 */
@Component
public class DemoSettings {

    private static String env(String name, String fallback) {
        String value = System.getenv(name);
        return value == null || value.isBlank() ? fallback : value;
    }

    public String aiServerUrl() {
        return env("AI_SERVER_URL", "http://127.0.0.1:8101");
    }

    public String aiChatPath() {
        return env("AI_CHAT_PATH", "/api/chat/text-stream");
    }

    /** AI 서버로 보내는 Authorization 헤더 값 그대로(예: "Bearer ..."). 비면 붙이지 않는다. */
    public String aiAuthorization() {
        return env("AI_AUTHORIZATION", null);
    }

    /** 채팅 요청의 skills 필드. DEMO_SKILLS="이름,이름" (비면 넣지 않는다) */
    public java.util.List<String> skills() {
        return java.util.Arrays.stream(env("DEMO_SKILLS", "").split(","))
                .map(String::trim)
                .filter(name -> !name.isEmpty())
                .toList();
    }

    /** 업로드 전 검사의 금지어 목록(쉼표 구분). */
    public String blockWords() {
        return env("DEMO_BLOCK_WORDS", "기밀,대외비");
    }

    /** 업로드 전 검사에서 걸리면 차단으로 볼지. */
    public boolean precheckBlock() {
        return Boolean.parseBoolean(env("DEMO_PRECHECK_BLOCK", "false"));
    }

    public String model() {
        return env("AI_MODEL", "default");
    }

    public String modelClassification() {
        return env("AI_MODEL_CLASSIFICATION", "internal");
    }

    public String provider() {
        return env("AI_PROVIDER", "local");
    }

    public String localModelUrl() {
        return env("LOCAL_MODEL_URL", null);
    }

    public String esServerUrl() {
        return env("ES_SERVER_URL", null);
    }

    public String esUser() {
        return env("ES_USER", null);
    }

    public String esPassword() {
        return env("ES_PASSWORD", null);
    }

    public String fileServerUrl() {
        return env("FILE_SERVER_URL", "http://127.0.0.1:8102/files");
    }

    public String fileServerToken() {
        return env("FILE_SERVER_TOKEN", null);
    }

    public long accountId() {
        return Long.parseLong(env("DEMO_ACCOUNT_ID", "1"));
    }

    public long domainId() {
        return Long.parseLong(env("DEMO_DOMAIN_ID", "1"));
    }

    public String filesDir() {
        return env("DEMO_FILES_DIR", "../demo-files");
    }

    /** 실제 파일 서버에 있는 첨부. DEMO_REAL_FILES="표시 이름=file_id,file_id" (이름을 빼면 file_id 가 이름) */
    public java.util.Map<String, String> realFiles() {
        java.util.Map<String, String> files = new java.util.LinkedHashMap<>();
        for (String pair : env("DEMO_REAL_FILES", "").split(",")) {
            int eq = pair.indexOf('=');
            String id = pair.substring(eq + 1).trim();
            if (!id.isEmpty()) {
                files.put(eq > 0 ? pair.substring(0, eq).trim() : id, id);
            }
        }
        return files;
    }
}
