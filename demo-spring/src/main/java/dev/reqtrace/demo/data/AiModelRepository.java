package dev.reqtrace.demo.data;

import java.util.Optional;
import org.springframework.data.jpa.repository.JpaRepository;

public interface AiModelRepository extends JpaRepository<AiModel, String> {

    Optional<AiModel> findFirstByDefaultModelTrue();
}
