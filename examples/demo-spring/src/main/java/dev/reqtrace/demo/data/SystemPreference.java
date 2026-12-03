package dev.reqtrace.demo.data;

import jakarta.persistence.Column;
import jakarta.persistence.Entity;
import jakarta.persistence.GeneratedValue;
import jakarta.persistence.GenerationType;
import jakarta.persistence.Id;
import jakarta.persistence.Table;

/** 도메인별 시스템 설정(임베딩 모델, 조직 지침 등). 이름·값 한 쌍. */
@Entity
@Table(name = "SystemPreferences")
public class SystemPreference {

    @Id
    @GeneratedValue(strategy = GenerationType.IDENTITY)
    private Long id;
    @Column(name = "domain_id")
    private Long domainId;
    @Column(name = "settingName")
    private String name;
    @Column(name = "settingValue")
    private String prefValue;

    protected SystemPreference() {
    }

    public String getName() {
        return name;
    }

    public String getPrefValue() {
        return prefValue;
    }
}
