package dev.reqtrace.demo.data;

import java.util.Optional;
import org.springframework.data.jpa.repository.JpaRepository;

public interface AiModelSpecRepository extends JpaRepository<AiModelSpec, Long> {

    Optional<AiModelSpec> findByAiModelId(String aiModelId);
}
