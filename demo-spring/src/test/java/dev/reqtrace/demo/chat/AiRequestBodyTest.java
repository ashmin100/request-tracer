package dev.reqtrace.demo.chat;

import static org.assertj.core.api.Assertions.assertThat;

import dev.reqtrace.demo.data.AiModel;
import dev.reqtrace.demo.data.AiModelSpec;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import org.junit.jupiter.api.Test;

class AiRequestBodyTest {

    private static AiModel model(String classification) {
        return new AiModel("m1", "qwen", classification, null);
    }

    private static final AiModelSpec SPEC = new AiModelSpec("m1", 12000, null, null);

    @Test
    void 사내_모델이면_local_model_url_을_넣는다() {
        Map<String, Object> body = new LinkedHashMap<>();
        AiRequestBody.putModel(body, model("internal"), SPEC, "http://llm:8000");
        assertThat(body).containsEntry("model", "qwen").containsEntry("model_classification", "internal")
                .containsEntry("local_model_url", "http://llm:8000").containsEntry("max_input_token", 12000)
                .containsEntry("api_key", null).containsEntry("max_output_token", null)
                .containsEntry("modelServiceName", null);
    }

    @Test
    void 외부_모델이면_local_model_url_을_넣지_않는다() {
        Map<String, Object> body = new LinkedHashMap<>();
        AiRequestBody.putModel(body, model("external"), SPEC, "http://llm:8000");
        assertThat(body).doesNotContainKey("local_model_url").containsEntry("api_key", null);
    }

    @Test
    void 모델_사양이_없으면_토큰_한도를_null_로_넣는다() {
        Map<String, Object> body = new LinkedHashMap<>();
        AiRequestBody.putModel(body, model("internal"), null, null);
        assertThat(body).containsEntry("max_input_token", null).containsEntry("max_output_token", null)
                .containsEntry("max_short_term_memory_token", null);
    }

    @Test
    void 첨부가_있을_때만_file_id_를_넣고_이전_첨부_목록은_늘_넣는다() {
        Map<String, Object> body = new LinkedHashMap<>();
        AiRequestBody.putFiles(body, List.of(), List.of());
        assertThat(body).doesNotContainKey("file_id").containsEntry("history_file_ids", List.of())
                .containsEntry("total_chunk_size", 0);

        AiRequestBody.putFiles(body, List.of("f1"), List.of("f0"));
        assertThat(body).containsEntry("file_id", List.of("f1")).containsEntry("history_file_ids", List.of("f0"));
    }

    @Test
    void 웹_검색을_켜면_엔진과_키를_넣는다() {
        Map<String, Object> off = new LinkedHashMap<>();
        AiRequestBody.putWebSearch(off, false, "tavily", "secret");
        assertThat(off).isEmpty();

        Map<String, Object> on = new LinkedHashMap<>();
        AiRequestBody.putWebSearch(on, true, "tavily", null);
        assertThat(on).containsEntry("use_web_search", true)
                .containsEntry("web_search_param", Map.of("engine", "tavily"));
    }

    @Test
    void 문서함을_고르면_id_와_색인을_넣는다() {
        Map<String, Object> none = new LinkedHashMap<>();
        AiRequestBody.putDocsbot(none, List.of(), "idx");
        assertThat(none).isEmpty();

        Map<String, Object> body = new LinkedHashMap<>();
        AiRequestBody.putDocsbot(body, List.of("d1"), "idx");
        assertThat(body).containsEntry("docsbot_ids", List.of("d1")).containsEntry("docsbot_es_index", "idx");
    }
}
