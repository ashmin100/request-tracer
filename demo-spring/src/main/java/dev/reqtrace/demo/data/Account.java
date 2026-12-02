package dev.reqtrace.demo.data;

import jakarta.persistence.Column;
import jakarta.persistence.Entity;
import jakarta.persistence.Id;
import jakarta.persistence.Table;

/** 사용자 계정. 대화 기억 같은 계정별 설정은 AccountSetting 에 있다. */
@Entity
@Table(name = "Account")
public class Account {

    @Id
    private Long id;
    @Column(name = "domain_id")
    private Long domainId;
    @Column(name = "userType")
    private String userType;
    @Column(name = "userName")
    private String displayName;

    protected Account() {
    }

    public Long getId() {
        return id;
    }

    public Long getDomainId() {
        return domainId;
    }

    public String getUserType() {
        return userType;
    }

    public String getDisplayName() {
        return displayName;
    }

}
