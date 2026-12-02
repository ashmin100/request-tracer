package dev.reqtrace.demo.chat;

import dev.reqtrace.demo.data.TokenLimitPerTarget;
import dev.reqtrace.demo.data.TokenLimitPerTargetRepository;
import dev.reqtrace.demo.data.TokenUsageQuery;
import io.opentelemetry.instrumentation.annotations.SpanAttribute;
import io.opentelemetry.instrumentation.annotations.WithSpan;
import java.time.Duration;
import org.springframework.scheduling.annotation.Async;
import org.springframework.stereotype.Component;

/**
 * 계정별 월 토큰 한도. 한도는 DB(TokenLimitPerTarget), 사용량은 ES 사용량 색인의 합계다.
 * 남은 양을 캐시에 두고, 없을 때만 둘을 읽는다.
 */
@Component
public class QuotaStep {

    private static final Duration REMAINING_TTL = Duration.ofMinutes(5);

    private final TokenLimitPerTargetRepository limits;
    private final TokenUsageQuery usage;
    private final Caches caches;

    public QuotaStep(TokenLimitPerTargetRepository limits, TokenUsageQuery usage, Caches caches) {
        this.limits = limits;
        this.usage = usage;
        this.caches = caches;
    }

    /** 한도 안이면 true. 남은 양은 캐시에서 먼저 찾고, 한도 행이 없으면 제한 없음으로 본다. */
    @WithSpan("chat.quota")
    public boolean available(long domainId, @SpanAttribute("app.account_id") long accountId, String serviceName) {
        Long remaining = caches.quotaRemaining.get(accountId);
        if (remaining == null) {
            remaining = remaining(domainId, accountId, serviceName);
            if (remaining == null) {
                return true;
            }
            caches.quotaRemaining.put(accountId, remaining, REMAINING_TTL);
        }
        return remaining > 0;
    }

    /** 답이 끝난 뒤 사용량을 다시 읽어 캐시를 고친다. 채팅 저장과 같은 스레드 풀을 다투지 않도록 따로 돈다. */
    @Async("quotaTaskExecutor")
    @WithSpan("chat.quota_update")
    public void refreshUsage(long domainId, @SpanAttribute("app.account_id") long accountId, String serviceName) {
        Long remaining = remaining(domainId, accountId, serviceName);
        if (remaining == null) {
            caches.quotaRemaining.remove(accountId);
        } else {
            caches.quotaRemaining.put(accountId, remaining, REMAINING_TTL);
        }
    }

    /** 한도 행이 없으면 null. */
    private Long remaining(long domainId, long accountId, String serviceName) {
        return limits.findFirstByDomainIdAndTargetTypeAndTargetId(domainId, "user", accountId)
                .map(TokenLimitPerTarget::getLimitQuota)
                .map(limit -> limit - usage.usedThisMonth(accountId, serviceName))
                .orElse(null);
    }
}
