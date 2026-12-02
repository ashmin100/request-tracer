package dev.reqtrace.demo.data;

import java.util.Collection;
import java.util.List;
import org.springframework.data.jpa.repository.JpaRepository;

public interface SystemPreferenceRepository extends JpaRepository<SystemPreference, Long> {

    List<SystemPreference> findByDomainIdAndNameIn(Long domainId, Collection<String> names);
}
