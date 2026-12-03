package dev.reqtrace.demo.data;

import jakarta.persistence.Column;
import jakarta.persistence.Entity;
import jakarta.persistence.GeneratedValue;
import jakarta.persistence.GenerationType;
import jakarta.persistence.Id;
import jakarta.persistence.Table;

/** 도메인별 준수 정책(금지어 필터, 개인정보 가리기 등). 이름·값 한 쌍. */
@Entity
@Table(name = "CompliancePolicy")
public class CompliancePolicy {

    @Id
    @GeneratedValue(strategy = GenerationType.IDENTITY)
    private Long id;
    @Column(name = "domain_id")
    private Long domainId;
    @Column(name = "name")
    private String name;
    @Column(name = "value")
    private String policyValue;

    protected CompliancePolicy() {
    }

    public String getName() {
        return name;
    }

    public String getPolicyValue() {
        return policyValue;
    }
}
