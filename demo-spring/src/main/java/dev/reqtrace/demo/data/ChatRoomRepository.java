package dev.reqtrace.demo.data;

import java.util.Optional;
import org.springframework.data.jpa.repository.JpaRepository;

public interface ChatRoomRepository extends JpaRepository<ChatRoom, String> {

    Optional<ChatRoom> findByIdAndDomainId(String id, Long domainId);
}
