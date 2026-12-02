package dev.reqtrace.demo.data;

import java.util.List;
import org.springframework.data.jpa.repository.JpaRepository;

public interface CompliancePolicyRepository extends JpaRepository<CompliancePolicy, Long> {

    List<CompliancePolicy> findByDomainId(Long domainId);
}
