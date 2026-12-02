package dev.reqtrace.demo.data;

import jakarta.persistence.Column;
import jakarta.persistence.Entity;
import jakarta.persistence.Id;
import jakarta.persistence.Table;

/** 계정별 설정. 대화 기억은 memoryEnabled 가 켜져 있을 때만 검색·저장 설정이 의미가 있다. */
@Entity
@Table(name = "accountsettings")
public class AccountSetting {

    @Id
    @Column(name = "account_id")
    private Long accountId;
    @Column(name = "memoryEnabled")
    private boolean memoryEnabled;
    @Column(name = "memorySearchEnabled")
    private boolean memorySearchEnabled;
    @Column(name = "memorySaveEnabled")
    private boolean memorySaveEnabled;

    protected AccountSetting() {
    }

    public boolean isMemSearch() {
        return memoryEnabled && memorySearchEnabled;
    }

    public void setMemSearch(boolean enabled) {
        this.memorySearchEnabled = enabled;
    }

    public boolean isMemManage() {
        return memoryEnabled && memorySaveEnabled;
    }
}
