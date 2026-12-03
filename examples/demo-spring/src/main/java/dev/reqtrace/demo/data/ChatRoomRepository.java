package dev.reqtrace.demo.data;

import org.springframework.data.elasticsearch.repository.ElasticsearchRepository;

public interface ChatRoomRepository extends ElasticsearchRepository<ChatRoom, String> {

}
