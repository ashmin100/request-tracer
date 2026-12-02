package dev.reqtrace.demo.chat;

import static org.assertj.core.api.Assertions.assertThat;

import org.junit.jupiter.api.Test;

class PiiMaskerTest {

    @Test
    void 전화번호와_메일을_가리고_되돌린다() {
        PiiMasker.Masked masked = PiiMasker.mask("연락처 010-1234-5678, 메일 a.b@example.com 로 보내 줘");
        assertThat(masked.text()).doesNotContain("010-1234-5678").doesNotContain("a.b@example.com");
        assertThat(masked.originals()).hasSize(2);
        assertThat(PiiMasker.unmask(masked.text(), masked.originals()))
                .isEqualTo("연락처 010-1234-5678, 메일 a.b@example.com 로 보내 줘");
    }

    @Test
    void 개인정보가_없으면_그대로다() {
        PiiMasker.Masked masked = PiiMasker.mask("안녕하세요");
        assertThat(masked.text()).isEqualTo("안녕하세요");
        assertThat(masked.originals()).isEmpty();
    }
}
