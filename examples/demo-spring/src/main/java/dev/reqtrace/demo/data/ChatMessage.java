package dev.reqtrace.demo.data;

import java.time.OffsetDateTime;
import java.util.List;
import java.util.Map;
import org.springframework.data.annotation.Id;
import org.springframework.data.elasticsearch.annotations.DateFormat;
import org.springframework.data.elasticsearch.annotations.Document;
import org.springframework.data.elasticsearch.annotations.Field;
import org.springframework.data.elasticsearch.annotations.FieldType;
import org.springframework.data.elasticsearch.annotations.WriteTypeHint;

/**
 * 질문·답 한 건(ES). parentId 로 이전 메시지를 가리켜 대화 사슬을 만든다.
 * messageType 은 question(첨부 없는 질문)·multiMedia(첨부 있는 질문)·answer.
 */
@Document(indexName = ChatMessage.INDEX, createIndex = false, writeTypeHint = WriteTypeHint.FALSE)
public class ChatMessage {

    public static final String INDEX = "reqtrace-demo-chatmessage";

    @Id
    @Field(type = FieldType.Keyword)
    private String id;
    @Field(name = "domain_id", type = FieldType.Long)
    private Long domainId;
    @Field(name = "chatRoom_id", type = FieldType.Keyword)
    private String chatRoomId;
    @Field(name = "parentChatMsg_id", type = FieldType.Keyword)
    private String parentId;
    @Field(type = FieldType.Keyword)
    private String messageType;
    @Field(name = "messageData", type = FieldType.Text)
    private String content;
    @Field(name = "file_id", type = FieldType.Keyword)
    private List<String> fileIds;
    @Field(type = FieldType.Keyword)
    private String useStatus;
    @Field(type = FieldType.Date, format = DateFormat.strict_date_optional_time_nanos)
    private OffsetDateTime regDate;
    /** 딥 리서치 작업 id(researchTaskId) 등. */
    @Field(type = FieldType.Object)
    private Map<String, String> metadata;

    protected ChatMessage() {
    }

    public ChatMessage(String id, String chatRoomId, Long domainId, String parentId, String messageType, String content,
                       List<String> fileIds) {
        this.id = id;
        this.chatRoomId = chatRoomId;
        this.domainId = domainId;
        this.parentId = parentId;
        this.messageType = messageType;
        this.content = content;
        this.fileIds = fileIds;
        this.useStatus = "used";
        this.regDate = OffsetDateTime.now();
    }

    public String getId() {
        return id;
    }

    public String getChatRoomId() {
        return chatRoomId;
    }

    public Long getDomainId() {
        return domainId;
    }

    public String getParentId() {
        return parentId;
    }

    /** AI 서버 messages[] 의 role. 질문은 user, 답은 assistant. */
    public String role() {
        return "answer".equals(messageType) ? "assistant" : "user";
    }

    public String getContent() {
        return content;
    }

    public List<String> getFileIds() {
        return fileIds == null ? List.of() : fileIds;
    }

    public String getResearchTaskId() {
        return metadata == null ? null : metadata.get("researchTaskId");
    }

    public void setResearchTaskId(String researchTaskId) {
        this.metadata = researchTaskId == null ? null : Map.of("researchTaskId", researchTaskId);
    }
}
