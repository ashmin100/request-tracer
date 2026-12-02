package dev.reqtrace.demo.chat;

import dev.reqtrace.demo.data.AiModel;
import dev.reqtrace.demo.data.CompliancePolicy;
import dev.reqtrace.demo.data.CompliancePolicyRepository;
import dev.reqtrace.demo.data.SystemPreference;
import dev.reqtrace.demo.data.SystemPreferenceRepository;
import io.opentelemetry.instrumentation.annotations.WithSpan;
import java.time.Duration;
import java.util.List;
import java.util.Map;
import java.util.stream.Collectors;
import org.springframework.stereotype.Component;

/**
 * 준수 정책을 한 번 읽고, 개인정보 가리기와 질문 금지어 검사를 한다.
 * 가린 값의 원래 값은 답 id 로 캐시에 두었다가 답을 돌려줄 때 되돌린다.
 */
@Component
public class PolicyStep {

    private static final Duration PII_TTL = Duration.ofMinutes(10);

    /** question 은 AI 서버로 보낼 질문(가렸으면 가린 것), blockedMessage 가 있으면 AI 서버를 부르지 않는다. */
    public record Policy(String question, String blockedMessage, String blockWords, String answerBlockMessage) {
        boolean filterEnabled() {
            return blockWords != null;
        }
    }

    private final CompliancePolicyRepository policies;
    private final SystemPreferenceRepository preferences;
    private final Caches caches;

    public PolicyStep(CompliancePolicyRepository policies, SystemPreferenceRepository preferences, Caches caches) {
        this.policies = policies;
        this.preferences = preferences;
        this.caches = caches;
    }

    @WithSpan("chat.policy")
    public Policy apply(long domainId, AiModel model, String answerId, String question) {
        Map<String, String> policy = policies.findByDomainId(domainId).stream()
                .collect(Collectors.toMap(CompliancePolicy::getName, p -> p.getPolicyValue() == null ? "" : p.getPolicyValue(),
                        (a, b) -> a));

        String sent = question;
        if (shouldMask(domainId, model, policy)) {
            PiiMasker.Masked masked = PiiMasker.mask(question);
            if (!masked.originals().isEmpty()) {
                caches.piiOriginals.put(answerId, masked.originals(), PII_TTL);
                sent = masked.text();
            }
        }

        String blockWords = "true".equals(policy.get("block_word_filter")) ? policy.get("block_words") : null;
        String blocked = blockWords != null && !ForbiddenWords.find(question, blockWords).isEmpty()
                ? policy.getOrDefault("block_word_question_message", "") : null;
        return new Policy(sent, blocked, blockWords, policy.getOrDefault("block_word_answer_message", ""));
    }

    /** 가리기 정책이 켜져 있고, 시스템 설정의 대상(external·all)에 이 모델이 들면 가린다. */
    private boolean shouldMask(long domainId, AiModel model, Map<String, String> policy) {
        if (!"true".equals(policy.get("pii_mask"))) {
            return false;
        }
        String scope = preferences.findByDomainIdAndNameIn(domainId, List.of("pii_mask_scope")).stream()
                .map(SystemPreference::getPrefValue).findFirst().orElse("external");
        return "all".equals(scope) || !"internal".equals(model.getClassification());
    }
}
