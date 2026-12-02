package dev.reqtrace.demo.data;

import java.util.List;
import org.springframework.data.elasticsearch.repository.ElasticsearchRepository;

public interface ChatMessageRepository extends ElasticsearchRepository<ChatMessage, String> {

    List<ChatMessage> findByChatRoomIdAndDomainIdAndUseStatus(String chatRoomId, Long domainId, String useStatus);
}
