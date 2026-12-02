package dev.reqtrace.demo.data;

import jakarta.persistence.Entity;
import jakarta.persistence.Id;
import jakarta.persistence.Table;

/** 사용자 계정과 계정별 설정(대화 기억 사용 여부 등). */
@Entity
@Table(name = "accounts")
public class Account {

    @Id
    private Long id;
    private Long domainId;
    private String userType;
    private String displayName;
    private boolean memSearch;
    private boolean memManage;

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

    public boolean isMemSearch() {
        return memSearch;
    }

    public void setMemSearch(boolean memSearch) {
        this.memSearch = memSearch;
    }

    public boolean isMemManage() {
        return memManage;
    }

}
