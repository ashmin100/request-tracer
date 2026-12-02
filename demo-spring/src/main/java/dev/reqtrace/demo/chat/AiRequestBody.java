package dev.reqtrace.demo.chat;

import dev.reqtrace.demo.data.AiModel;
import dev.reqtrace.demo.data.AiModelSpec;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;

/** AI 서버 채팅 요청 본문의 묶음별 채우기. 늘 보내는 키는 값이 없어도 null 로 넣는다. */
final class AiRequestBody {

    private AiRequestBody() {
    }

    static void putIfSet(Map<String, Object> body, String key, Object value) {
        if (value != null) {
            body.put(key, value);
        }
    }

    /**
     * 모델과 토큰 한도(spec, 없으면 null). 사내 모델이면 local_model_url 을 넣는다(AI 서버 도구가 이 주소로 모델을 부른다).
     * api_key 는 늘 null 이다. 시연은 외부 모델 키를 두지 않는다.
     */
    static void putModel(Map<String, Object> body, AiModel model, AiModelSpec spec, String localModelUrl) {
        boolean internal = "internal".equals(model.getClassification());
        body.put("model", model.getName());
        body.put("modelServiceName", model.getServiceName());
        body.put("model_classification", model.getClassification());
        body.put("api_key", null);
        if (internal) {
            body.put("local_model_url", localModelUrl);
        }
        body.put("max_input_token", spec == null ? null : spec.getMaxInputToken());
        body.put("max_output_token", spec == null ? null : spec.getMaxOutputToken());
        body.put("max_short_term_memory_token", spec == null ? null : spec.getMaxShortTermMemoryToken());
    }

    /** 이번 질문의 첨부(file_id)는 있을 때만, 이전 대화에 붙었던 첨부(history_file_ids)는 늘 넣는다. */
    static void putFiles(Map<String, Object> body, List<String> fileIds, List<String> historyFileIds) {
        if (!fileIds.isEmpty()) {
            body.put("file_id", fileIds);
        }
        body.put("history_file_ids", historyFileIds);
        body.put("total_chunk_size", 0);
    }

    /** 웹 검색을 켰을 때만 넣는다. 끄면 AI 서버 기본값(끔)이다. */
    static void putWebSearch(Map<String, Object> body, boolean use, String engine, String key) {
        if (!use) {
            return;
        }
        body.put("use_web_search", true);
        Map<String, Object> param = new LinkedHashMap<>();
        param.put("engine", engine);
        putIfSet(param, "search_api_key", key);
        body.put("web_search_param", param);
    }

    static void putDocsbot(Map<String, Object> body, List<String> ids, Object esIndex) {
        if (ids.isEmpty()) {
            return;
        }
        body.put("docsbot_ids", ids);
        putIfSet(body, "docsbot_es_index", esIndex);
    }
}
