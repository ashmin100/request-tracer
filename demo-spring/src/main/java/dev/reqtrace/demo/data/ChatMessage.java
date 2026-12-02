package dev.reqtrace.demo.data;

import jakarta.persistence.Entity;
import jakarta.persistence.Id;
import jakarta.persistence.Table;
import java.time.LocalDateTime;
import java.util.Arrays;
import java.util.List;

/** 질문·답 한 건. parentId 로 이전 메시지를 가리켜 대화 사슬을 만든다. fileIds 는 쉼표 구분. */
@Entity
@Table(name = "chat_messages")
public class ChatMessage {

    @Id
    private String id;
    private String chatRoomId;
    private Long domainId;
    private String parentId;
    private String role;
    private String content;
    private String fileIds;
    private String researchTaskId;
    private LocalDateTime regDate;

    protected ChatMessage() {
    }

    public ChatMessage(String id, String chatRoomId, Long domainId, String parentId, String role, String content,
                       String fileIds) {
        this.id = id;
        this.chatRoomId = chatRoomId;
        this.domainId = domainId;
        this.parentId = parentId;
        this.role = role;
        this.content = content;
        this.fileIds = fileIds;
        this.regDate = LocalDateTime.now();
    }

    public String getId() {
        return id;
    }

    public String getChatRoomId() {
        return chatRoomId;
    }

    public String getParentId() {
        return parentId;
    }

    public String getRole() {
        return role;
    }

    public String getContent() {
        return content;
    }

    public List<String> fileIdList() {
        if (fileIds == null || fileIds.isBlank()) {
            return List.of();
        }
        return Arrays.stream(fileIds.split(",")).map(String::trim).filter(s -> !s.isEmpty()).toList();
    }

    public String getResearchTaskId() {
        return researchTaskId;
    }

    public void setResearchTaskId(String researchTaskId) {
        this.researchTaskId = researchTaskId;
    }
}
