package dev.reqtrace.demo.data;

import jakarta.persistence.Entity;
import jakarta.persistence.GeneratedValue;
import jakarta.persistence.GenerationType;
import jakarta.persistence.Id;
import jakarta.persistence.Table;
import java.time.LocalDateTime;

/** 질문·답 사용 기록. kind 는 question 또는 answer. */
@Entity
@Table(name = "usage_logs")
public class UsageLog {

    @Id
    @GeneratedValue(strategy = GenerationType.IDENTITY)
    private Long id;
    private Long accountId;
    private Long domainId;
    private String kind;
    private String modelId;
    private LocalDateTime regDate;

    protected UsageLog() {
    }

    public UsageLog(Long accountId, Long domainId, String kind, String modelId) {
        this.accountId = accountId;
        this.domainId = domainId;
        this.kind = kind;
        this.modelId = modelId;
        this.regDate = LocalDateTime.now();
    }
}
