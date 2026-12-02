package dev.reqtrace.demo.data;

import java.util.List;
import java.util.Optional;
import org.springframework.data.jpa.repository.JpaRepository;

public interface ChatMessageRepository extends JpaRepository<ChatMessage, String> {

    List<ChatMessage> findByChatRoomIdAndDomainId(String chatRoomId, Long domainId);

    Optional<ChatMessage> findByIdAndDomainId(String id, Long domainId);
}
