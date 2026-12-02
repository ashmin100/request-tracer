package dev.reqtrace.demo.chat;

import dev.reqtrace.demo.data.TokenQuota;
import dev.reqtrace.demo.data.TokenQuotaRepository;
import io.opentelemetry.instrumentation.annotations.SpanAttribute;
import io.opentelemetry.instrumentation.annotations.WithSpan;
import java.time.Duration;
import org.springframework.scheduling.annotation.Async;
import org.springframework.stereotype.Component;

/** 계정별 사용 한도. 남은 양을 캐시에 두고, 없을 때만 DB 에서 읽는다. */
@Component
public class QuotaStep {

    private static final Duration REMAINING_TTL = Duration.ofMinutes(5);

    private final TokenQuotaRepository quotas;
    private final Caches caches;

    public QuotaStep(TokenQuotaRepository quotas, Caches caches) {
        this.quotas = quotas;
        this.caches = caches;
    }

    /** 한도 안이면 true. 남은 양은 캐시에서 먼저 찾고, 한도 행이 없으면 제한 없음으로 본다. */
    @WithSpan("chat.quota")
    public boolean available(@SpanAttribute("app.account_id") long accountId) {
        Long remaining = caches.quotaRemaining.get(accountId);
        if (remaining == null) {
            TokenQuota quota = quotas.findById(accountId).orElse(null);
            if (quota == null) {
                return true;
            }
            remaining = quota.getMonthlyLimit() - quota.getUsed();
            caches.quotaRemaining.put(accountId, remaining, REMAINING_TTL);
        }
        return remaining > 0;
    }

    /** 답이 끝난 뒤 사용량을 더한다. 채팅 저장과 같은 스레드 풀을 다투지 않도록 따로 돈다. */
    @Async("quotaTaskExecutor")
    @WithSpan("chat.quota_update")
    public void addUsage(@SpanAttribute("app.account_id") long accountId, long amount) {
        quotas.findById(accountId).ifPresent(quota -> {
            quota.addUsed(amount);
            quotas.save(quota);
        });
        caches.quotaRemaining.remove(accountId);
    }
}
