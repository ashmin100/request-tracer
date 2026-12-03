package dev.reqtrace.demo.chat;

import static org.assertj.core.api.Assertions.assertThat;

import java.time.Duration;
import java.util.concurrent.atomic.AtomicLong;
import org.junit.jupiter.api.Test;

class TtlCacheTest {

    @Test
    void 만료_전에는_값을_돌려준다() {
        AtomicLong now = new AtomicLong(0);
        TtlCache<String, String> cache = new TtlCache<>(now::get);
        cache.put("k", "v", Duration.ofSeconds(10));
        now.set(9_999);
        assertThat(cache.get("k")).isEqualTo("v");
    }

    @Test
    void 만료되면_null_을_돌려준다() {
        AtomicLong now = new AtomicLong(0);
        TtlCache<String, String> cache = new TtlCache<>(now::get);
        cache.put("k", "v", Duration.ofSeconds(10));
        now.set(10_000);
        assertThat(cache.get("k")).isNull();
    }
}
