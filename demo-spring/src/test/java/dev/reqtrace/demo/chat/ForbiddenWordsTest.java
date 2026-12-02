package dev.reqtrace.demo.chat;

import static org.assertj.core.api.Assertions.assertThat;

import org.junit.jupiter.api.Test;

class ForbiddenWordsTest {

    @Test
    void 목록에_있는_단어만_찾는다() {
        assertThat(ForbiddenWords.find("이 자료는 대외비 입니다", "기밀, 대외비")).containsExactly("대외비");
    }

    @Test
    void 목록이_비면_아무것도_찾지_않는다() {
        assertThat(ForbiddenWords.find("기밀", "")).isEmpty();
        assertThat(ForbiddenWords.find("기밀", null)).isEmpty();
    }
}
