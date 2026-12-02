package dev.reqtrace.demo.auth;

import dev.reqtrace.demo.DemoSettings;
import dev.reqtrace.demo.data.AccountRepository;
import java.util.Map;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RestController;

/** 시연 로그인. 비밀번호 없이 시연 계정(DEMO_ACCOUNT_ID) 토큰을 준다. 시연 밖에서 쓰지 않는다. */
@RestController
public class LoginController {

    private final DemoTokens tokens;
    private final DemoSettings settings;
    private final AccountRepository accounts;

    public LoginController(DemoTokens tokens, DemoSettings settings, AccountRepository accounts) {
        this.tokens = tokens;
        this.settings = settings;
        this.accounts = accounts;
    }

    @PostMapping("/api/demo/login")
    public Map<String, Object> login() {
        return Map.of("accessToken", tokens.issue(settings.accountId(), settings.domainId()), "tokenType", "Bearer");
    }

    public record MemoryInput(boolean enabled) {
    }

    /** 시연 계정의 「대화 기억 사용」 설정. 채팅 요청의 mem_params.mem_search 가 이 값을 따른다. */
    @PostMapping("/api/demo/account/memory")
    public Map<String, Object> memory(@RequestBody MemoryInput input) {
        accounts.findById(settings.accountId()).ifPresent(account -> {
            account.setMemSearch(input.enabled());
            accounts.save(account);
        });
        return Map.of("success", true, "memSearch", input.enabled());
    }
}
