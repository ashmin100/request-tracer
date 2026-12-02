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

    /** 쉼표로 나눈 목록. 비면 빈 목록. */
    private static java.util.List<String> csv(String name) {
        return java.util.Arrays.stream(env(name, "").split(","))
                .map(String::trim)
                .filter(value -> !value.isEmpty())
                .toList();
    }

    /** 채팅 요청의 skills 필드. DEMO_SKILLS="이름,이름" (비면 넣지 않는다) */
    public java.util.List<String> skills() {
        return csv("DEMO_SKILLS");
    }

    /** 화면에서 고를 수 있는 문서함 id. DEMO_DOCSBOT_IDS="id,id" */
    public java.util.List<String> docsbotIds() {
        return csv("DEMO_DOCSBOT_IDS");
    }

    /** 웹 검색 엔진. AI 서버 채팅은 현재 tavily 만 받는다. */
    public String webSearchEngine() {
        return env("DEMO_WEB_SEARCH_ENGINE", "tavily");
    }

    /** 웹 검색 API 키(비밀). 비면 AI 서버 환경 변수의 키를 쓴다. */
    public String searchApiKey() {
        return env("SEARCH_API_KEY", null);
    }

    /** 대화 기억 사용 시 기억 편집 도구(파일 서버 /api/memories 쓰기)까지 켤지. */
    public boolean memoryManage() {
        return Boolean.parseBoolean(env("DEMO_MEM_MANAGE", "false"));
    }

    /** 대화 기억 검색 결과에 붙는 채팅방 링크의 앞부분. */
    public String chatroomLinkUrl() {
        return env("DEMO_CHATROOM_LINK_URL", null);
    }

    public String embeddedModel() {
        return env("DEMO_EMBEDDED_MODEL", null);
    }

    public String embeddedModelClassification() {
        return env("DEMO_EMBEDDED_MODEL_CLASSIFICATION", "internal");
    }

    public String localEmbeddingUrl() {
        return env("LOCAL_EMBEDDING_URL", null);
    }

    public String rerankModelUrl() {
        return env("RERANK_MODEL_URL", null);
    }

    /** 문서함 학습 소스 색인 이름. 비면 AI 서버 기본값. */
    public String docsbotEsIndex() {
        return env("DEMO_DOCSBOT_ES_INDEX", null);
    }

    /** 딥 리서치 작업·출처를 쓰는 색인 이름. 작업 색인이 없으면 딥 리서치를 보내지 않는다. */
    public String researchIndex() {
        return env("DEMO_RESEARCH_INDEX", null);
    }

    public String researchSourceIndex() {
        return env("DEMO_RESEARCH_SOURCE_INDEX", null);
    }

    /** AI 서버가 딥 리서치 결과를 돌려보내는 주소(이 Spring). */
    public String webServerUrl() {
        return env("DEMO_WEB_SERVER_URL", "http://127.0.0.1:8102");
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

    /** 사내 모델 주소. 사내 모델일 때만 요청에 넣는다(AI 서버 표 분석 도구 등이 이 주소로 모델을 부른다). */
    public String localModelUrl() {
        return env("DEMO_LOCAL_MODEL_URL", env("LOCAL_MODEL_URL", null));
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

    /** 시연 Spring 이 채팅방·메시지·첨부를 기록하는 ES(42). AI 서버로 넘기는 ES_SERVER_URL 과 따로 둔다. */
    public String demoEsUrl() {
        return env("DEMO_ES_URL", null);
    }

    public String demoEsUser() {
        return env("DEMO_ES_USER", null);
    }

    public String demoEsPassword() {
        return env("DEMO_ES_PASSWORD", null);
    }

    /** 자체 서명 인증서인 시연 ES 에 붙을 때만 true. 인증서·호스트 이름 검증을 끈다. */
    public boolean demoEsInsecure() {
        return Boolean.parseBoolean(env("DEMO_ES_INSECURE", "false"));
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
