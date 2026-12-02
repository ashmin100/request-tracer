package dev.reqtrace.demo.auth;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;

import org.junit.jupiter.api.Test;
import org.springframework.security.oauth2.jwt.JwtException;

class DemoTokensTest {

    @Test
    void 발급한_토큰을_검증하면_계정과_도메인이_나온다() {
        DemoTokens tokens = new DemoTokens();
        DemoTokens.Claims claims = tokens.verify(tokens.issue(7L, 3L));
        assertThat(claims.accountId()).isEqualTo(7L);
        assertThat(claims.domainId()).isEqualTo(3L);
    }

    @Test
    void 다른_키로_서명한_토큰은_거절한다() {
        String foreign = new DemoTokens().issue(7L, 3L);
        assertThatThrownBy(() -> new DemoTokens().verify(foreign)).isInstanceOf(JwtException.class);
    }

    @Test
    void 바꾼_토큰은_거절한다() {
        DemoTokens tokens = new DemoTokens();
        String token = tokens.issue(7L, 3L);
        String tampered = token.substring(0, token.length() - 2) + (token.endsWith("A") ? "BB" : "AA");
        assertThatThrownBy(() -> tokens.verify(tampered)).isInstanceOf(JwtException.class);
    }
}
