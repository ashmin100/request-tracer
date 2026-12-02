package dev.reqtrace.demo.data;

import java.util.Collection;
import java.util.List;
import java.util.Optional;
import org.springframework.data.elasticsearch.repository.ElasticsearchRepository;

public interface ChatFileRepository extends ElasticsearchRepository<ChatFile, String> {

    List<ChatFile> findByDomainIdAndIdIn(Long domainId, Collection<String> ids);

    Optional<ChatFile> findFirstByDomainIdAndFilename(Long domainId, String filename);
}
