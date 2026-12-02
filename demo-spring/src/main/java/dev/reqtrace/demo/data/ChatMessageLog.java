package dev.reqtrace.demo.data;

import java.time.OffsetDateTime;
import java.util.UUID;
import org.springframework.data.annotation.Id;
import org.springframework.data.elasticsearch.annotations.DateFormat;
import org.springframework.data.elasticsearch.annotations.Document;
import org.springframework.data.elasticsearch.annotations.Field;
import org.springframework.data.elasticsearch.annotations.FieldType;
import org.springframework.data.elasticsearch.annotations.WriteTypeHint;

/** 질문·답 사용 기록(ES). logType 은 question 또는 answer. */
@Document(indexName = ChatMessageLog.INDEX, createIndex = false, writeTypeHint = WriteTypeHint.FALSE)
public class ChatMessageLog {

    public static final String INDEX = "reqtrace-demo-chatmessagelog";

    @Id
    @Field(type = FieldType.Keyword)
    private String id;
    @Field(name = "domain_id", type = FieldType.Long)
    private Long domainId;
    @Field(name = "account_id", type = FieldType.Long)
    private Long accountId;
    @Field(type = FieldType.Keyword)
    private String logType;
    @Field(name = "llmModel_id", type = FieldType.Keyword)
    private String modelId;
    @Field(type = FieldType.Date, format = DateFormat.strict_date_optional_time_nanos)
    private OffsetDateTime regDate;

    protected ChatMessageLog() {
    }

    public ChatMessageLog(Long accountId, Long domainId, String logType, String modelId) {
        this.id = UUID.randomUUID().toString();
        this.accountId = accountId;
        this.domainId = domainId;
        this.logType = logType;
        this.modelId = modelId;
        this.regDate = OffsetDateTime.now();
    }
}
