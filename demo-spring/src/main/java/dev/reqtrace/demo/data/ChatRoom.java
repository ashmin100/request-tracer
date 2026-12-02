package dev.reqtrace.demo.data;

import java.time.OffsetDateTime;
import java.util.Map;
import org.springframework.data.annotation.Id;
import org.springframework.data.elasticsearch.annotations.DateFormat;
import org.springframework.data.elasticsearch.annotations.Document;
import org.springframework.data.elasticsearch.annotations.Field;
import org.springframework.data.elasticsearch.annotations.FieldType;
import org.springframework.data.elasticsearch.annotations.WriteTypeHint;

/** 채팅방(ES). citations 는 지금까지 쓴 인용 목록으로, 검색하지 않으므로 색인하지 않는다. */
@Document(indexName = ChatRoom.INDEX, createIndex = false, writeTypeHint = WriteTypeHint.FALSE)
public class ChatRoom {

    public static final String INDEX = "reqtrace-demo-chatroom";

    @Id
    @Field(type = FieldType.Keyword)
    private String id;
    @Field(name = "domain_id", type = FieldType.Long)
    private Long domainId;
    @Field(name = "account_id", type = FieldType.Long)
    private Long accountId;
    @Field(name = "chatRoomTitle", type = FieldType.Text)
    private String title;
    @Field(type = FieldType.Keyword)
    private String useStatus;
    @Field(type = FieldType.Date, format = DateFormat.strict_date_optional_time_nanos)
    private OffsetDateTime regDate;
    @Field(type = FieldType.Object, enabled = false)
    private Map<String, Object> citations;

    protected ChatRoom() {
    }

    public ChatRoom(String id, Long domainId, Long accountId) {
        this.id = id;
        this.domainId = domainId;
        this.accountId = accountId;
        this.useStatus = "used";
        this.regDate = OffsetDateTime.now();
    }

    public String getId() {
        return id;
    }

    public Long getDomainId() {
        return domainId;
    }

    public Long getAccountId() {
        return accountId;
    }

    public String getTitle() {
        return title;
    }

    public void setTitle(String title) {
        this.title = title;
    }

    public Map<String, Object> getCitations() {
        return citations;
    }

    public void setCitations(Map<String, Object> citations) {
        this.citations = citations;
    }
}
