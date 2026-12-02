package dev.reqtrace.demo.data;

import jakarta.persistence.Column;
import jakarta.persistence.Entity;
import jakarta.persistence.Id;
import jakarta.persistence.Table;

/** 고를 수 있는 모델. 토큰 한도는 AiModelSpec 에 있다. */
@Entity
@Table(name = "AiModel")
public class AiModel {

    /** 화면이 모델을 고르지 않을 때 쓰는 시연 모델. */
    public static final String DEFAULT_ID = "default";

    @Id
    private String id;
    @Column(name = "modelName")
    private String name;
    @Column(name = "modelClassification")
    private String classification;
    @Column(name = "serviceName")
    private String serviceName;

    protected AiModel() {
    }

    public AiModel(String id, String name, String classification, String serviceName) {
        this.id = id;
        this.name = name;
        this.classification = classification;
        this.serviceName = serviceName;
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
}
