package dev.reqtrace.demo.data;

import java.util.Optional;
import org.springframework.data.jpa.repository.JpaRepository;

public interface ServerRepository extends JpaRepository<Server, Long> {

    Optional<Server> findFirstByServerTypeAndRole(String serverType, String role);
}
