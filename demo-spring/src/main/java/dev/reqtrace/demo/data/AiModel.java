package dev.reqtrace.demo.data;

import jakarta.persistence.Column;
import jakarta.persistence.Entity;
import jakarta.persistence.Id;
import jakarta.persistence.Table;

/** 고를 수 있는 모델과 모델별 토큰 한도. */
@Entity
@Table(name = "ai_models")
public class AiModel {

    @Id
    private String id;
    private String name;
    private String classification;
    private String serviceName;
    private String apiKey;
    private Integer maxInputToken;
    private Integer maxOutputToken;
    private Integer maxShortTermMemoryToken;
    @Column(name = "is_default")
    private boolean defaultModel;

    protected AiModel() {
    }

    public AiModel(String id, String name, String classification, String serviceName, String apiKey,
                   Integer maxInputToken, Integer maxOutputToken, Integer maxShortTermMemoryToken, boolean defaultModel) {
        this.id = id;
        this.name = name;
        this.classification = classification;
        this.serviceName = serviceName;
        this.apiKey = apiKey;
        this.maxInputToken = maxInputToken;
        this.maxOutputToken = maxOutputToken;
        this.maxShortTermMemoryToken = maxShortTermMemoryToken;
        this.defaultModel = defaultModel;
    }

    public String getId() {
        return id;
    }

    public String getName() {
        return name;
    }

    public String getClassification() {
        return classification;
    }

    public String getServiceName() {
        return serviceName;
    }

    public String getApiKey() {
        return apiKey;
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
