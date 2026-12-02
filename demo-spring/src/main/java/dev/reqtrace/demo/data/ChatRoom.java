package dev.reqtrace.demo.data;

import jakarta.persistence.Entity;
import jakarta.persistence.Id;
import jakarta.persistence.Table;
import java.time.LocalDateTime;

/** 채팅방. citations 는 지금까지 쓴 인용 목록(JSON). */
@Entity
@Table(name = "chat_rooms")
public class ChatRoom {

    @Id
    private String id;
    private Long domainId;
    private Long accountId;
    private String title;
    private String citations;
    private LocalDateTime regDate;

    protected ChatRoom() {
    }

    public ChatRoom(String id, Long domainId, Long accountId) {
        this.id = id;
        this.domainId = domainId;
        this.accountId = accountId;
        this.regDate = LocalDateTime.now();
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

    public String getCitations() {
        return citations;
    }

    public void setCitations(String citations) {
        this.citations = citations;
    }
}
