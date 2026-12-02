package dev.reqtrace.demo.data;

import java.util.Optional;
import org.springframework.data.jpa.repository.Query;
import org.springframework.data.repository.query.Param;
import org.springframework.data.jpa.repository.JpaRepository;

public interface AccountRepository extends JpaRepository<Account, Long> {

    Optional<Account> findByDomainIdAndId(Long domainId, Long id);

    /** slow_db 재현: sleepMs 만큼 DB 안에서 쉬었다가 돌려준다. */
    @Query(value = "SELECT * FROM accounts WHERE id = :id AND SLEEP_MS(:sleepMs) = 0", nativeQuery = true)
    Optional<Account> findByIdSlowly(@Param("id") Long id, @Param("sleepMs") long sleepMs);
}
