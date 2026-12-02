package dev.reqtrace.demo.data;

import java.util.Optional;
import org.springframework.data.jpa.repository.JpaRepository;

public interface TokenLimitPerTargetRepository extends JpaRepository<TokenLimitPerTarget, Long> {

    Optional<TokenLimitPerTarget> findFirstByDomainIdAndTargetTypeAndTargetId(Long domainId, String targetType,
                                                                               Long targetId);
}
