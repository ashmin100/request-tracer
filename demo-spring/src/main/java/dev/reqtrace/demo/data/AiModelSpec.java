package dev.reqtrace.demo.data;

import jakarta.persistence.Column;
import jakarta.persistence.Entity;
import jakarta.persistence.Id;
import jakarta.persistence.Table;

/** 모델별 토큰 한도. */
@Entity
@Table(name = "AiModelSpec")
public class AiModelSpec {

    @Id
    private Long id;
    @Column(name = "aiModel_id")
    private String aiModelId;
    @Column(name = "maxInputToken")
    private Integer maxInputToken;
    @Column(name = "maxOutputToken")
    private Integer maxOutputToken;
    @Column(name = "maxShortTermMemoryToken")
    private Integer maxShortTermMemoryToken;

    protected AiModelSpec() {
    }

    public AiModelSpec(String aiModelId, Integer maxInputToken, Integer maxOutputToken,
                       Integer maxShortTermMemoryToken) {
        this.aiModelId = aiModelId;
        this.maxInputToken = maxInputToken;
        this.maxOutputToken = maxOutputToken;
        this.maxShortTermMemoryToken = maxShortTermMemoryToken;
    }

    public Integer getMaxInputToken() {
        return maxInputToken;
    }

    public Integer getMaxOutputToken() {
        return maxOutputToken;
    }

    public Integer getMaxShortTermMemoryToken() {
        return maxShortTermMemoryToken;
    }
}
