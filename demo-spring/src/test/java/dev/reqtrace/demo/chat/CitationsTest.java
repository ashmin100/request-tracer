package dev.reqtrace.demo.chat;

import static org.assertj.core.api.Assertions.assertThat;

import java.util.Map;
import org.junit.jupiter.api.Test;

class CitationsTest {

    @Test
    void 마지막_인용_번호는_숫자_키의_최댓값이다() {
        assertThat(Citations.lastIndex(Map.of("1", Map.of(), "7", Map.of(), "x", Map.of()))).isEqualTo(7);
        assertThat(Citations.lastIndex(Map.of())).isZero();
        assertThat(Citations.lastIndex(null)).isZero();
    }
}
