package dev.reqtrace.demo.auth;

import dev.reqtrace.demo.data.Account;
import dev.reqtrace.demo.data.AccountRepository;
import dev.reqtrace.demo.data.DomainRepository;
import io.opentelemetry.instrumentation.annotations.WithSpan;
import org.springframework.stereotype.Service;

/** 토큰 서명 확인 → 도메인 → 계정 순으로 확인해 사용자를 만든다. 어느 하나라도 맞지 않으면 null. */
@Service
public class AuthService {

    private final DemoTokens tokens;
    private final DomainRepository domains;
    private final AccountRepository accounts;

    public AuthService(DemoTokens tokens, DomainRepository domains, AccountRepository accounts) {
        this.tokens = tokens;
        this.domains = domains;
        this.accounts = accounts;
    }

    @WithSpan("chat.authenticate")
    public DemoPrincipal authenticate(String token) {
        DemoTokens.Claims claims = tokens.verify(token);
        if (domains.findById(claims.domainId()).isEmpty()) {
            return null;
        }
        Account account = accounts.findByDomainIdAndId(claims.domainId(), claims.accountId()).orElse(null);
        if (account == null) {
            return null;
        }
        return new DemoPrincipal(account.getId(), account.getDomainId(), account.getUserType());
    }
}
