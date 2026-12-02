package dev.reqtrace.demo.data;

import java.time.OffsetDateTime;
import org.springframework.data.annotation.Id;
import org.springframework.data.elasticsearch.annotations.DateFormat;
import org.springframework.data.elasticsearch.annotations.Document;
import org.springframework.data.elasticsearch.annotations.Field;
import org.springframework.data.elasticsearch.annotations.FieldType;
import org.springframework.data.elasticsearch.annotations.WriteTypeHint;

/**
 * 토큰 사용량 기록(ES). 실제 서비스에서는 AI 서버가 쓰고 Spring 은 합계만 읽는다.
 * 시연 Spring 도 읽기만 하므로 이 색인은 비어 있고 사용량은 0 으로 나온다. 클래스는 색인 매핑을 만드는 데만 쓴다.
 */
@Document(indexName = TokenUsage.INDEX, createIndex = false, writeTypeHint = WriteTypeHint.FALSE)
public class TokenUsage {

    public static final String INDEX = "reqtrace-demo-token-usage";

    @Id
    @Field(type = FieldType.Keyword)
    private String id;
    @Field(name = "account_id", type = FieldType.Long)
    private Long accountId;
    @Field(type = FieldType.Keyword)
    private String modelServiceName;
    @Field(type = FieldType.Date, format = DateFormat.strict_date_optional_time_nanos)
    private OffsetDateTime requestDate;
    @Field(type = FieldType.Long)
    private Long totalTokens;

    protected TokenUsage() {
    }
}
