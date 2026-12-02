package dev.reqtrace.demo.data;

import jakarta.persistence.Entity;
import jakarta.persistence.Id;
import jakarta.persistence.Table;

/** 계정별 월 사용 한도와 사용량(답 글자 수로 어림). */
@Entity
@Table(name = "token_quotas")
public class TokenQuota {

    @Id
    private Long accountId;
    private long monthlyLimit;
    private long used;

    protected TokenQuota() {
    }

    public long getMonthlyLimit() {
        return monthlyLimit;
    }

    public long getUsed() {
        return used;
    }

    public void addUsed(long amount) {
        used += amount;
    }

}
