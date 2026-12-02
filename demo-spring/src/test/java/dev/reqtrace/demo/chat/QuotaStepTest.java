package dev.reqtrace.demo.chat;

import static org.assertj.core.api.Assertions.assertThat;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.ArgumentMatchers.anyLong;
import static org.mockito.Mockito.mock;
import static org.mockito.Mockito.never;
import static org.mockito.Mockito.times;
import static org.mockito.Mockito.verify;
import static org.mockito.Mockito.when;

import dev.reqtrace.demo.data.TokenLimitPerTarget;
import dev.reqtrace.demo.data.TokenLimitPerTargetRepository;
import dev.reqtrace.demo.data.TokenUsageQuery;
import java.util.Optional;
import org.junit.jupiter.api.Test;

class QuotaStepTest {

    private final TokenLimitPerTargetRepository limits = mock(TokenLimitPerTargetRepository.class);
    private final TokenUsageQuery usage = mock(TokenUsageQuery.class);
    private final QuotaStep quota = new QuotaStep(limits, usage, new Caches());

    private void limit(long value) {
        TokenLimitPerTarget row = mock(TokenLimitPerTarget.class);
        when(row.getLimitQuota()).thenReturn(value);
        when(limits.findFirstByDomainIdAndTargetTypeAndTargetId(1L, "user", 7L)).thenReturn(Optional.of(row));
    }

    @Test
    void 한도_행이_없으면_제한_없음이고_사용량을_읽지_않는다() {
        when(limits.findFirstByDomainIdAndTargetTypeAndTargetId(1L, "user", 7L)).thenReturn(Optional.empty());
        assertThat(quota.available(1L, 7L, null)).isTrue();
        verify(usage, never()).usedThisMonth(anyLong(), any());
    }

    @Test
    void 한도에서_이번_달_사용량을_빼서_남은_양을_보고_캐시에_둔다() {
        limit(100);
        when(usage.usedThisMonth(7L, "svc")).thenReturn(100L);
        assertThat(quota.available(1L, 7L, "svc")).isFalse();
        assertThat(quota.available(1L, 7L, "svc")).isFalse();
        verify(usage, times(1)).usedThisMonth(7L, "svc");
    }

    @Test
    void 답이_끝난_뒤_사용량을_다시_읽어_캐시를_고친다() {
        limit(100);
        when(usage.usedThisMonth(7L, null)).thenReturn(100L, 10L);
        assertThat(quota.available(1L, 7L, null)).isFalse();
        quota.refreshUsage(1L, 7L, null);
        assertThat(quota.available(1L, 7L, null)).isTrue();
    }
}
