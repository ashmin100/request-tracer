package dev.reqtrace.demo.data;

import jakarta.persistence.Column;
import jakarta.persistence.Entity;
import jakarta.persistence.Id;
import jakarta.persistence.Table;

/** 대상(사용자 등)별 월 토큰 한도. 사용량은 여기 없고 ES 사용량 색인에서 합친다. */
@Entity
@Table(name = "TokenLimitPerTarget")
public class TokenLimitPerTarget {

    @Id
    private Long id;
    @Column(name = "domain_id")
    private Long domainId;
    @Column(name = "target_id")
    private Long targetId;
    @Column(name = "targetType")
    private String targetType;
    @Column(name = "limitQuota")
    private long limitQuota;

    protected TokenLimitPerTarget() {
    }

    public long getLimitQuota() {
        return limitQuota;
    }

}
