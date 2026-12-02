package dev.reqtrace.demo.chat;

import dev.reqtrace.demo.data.ChatRoom;
import java.util.Map;
import org.springframework.stereotype.Component;

/** 실제 서비스가 Redis 에 두는 값들. 시연은 프로세스 메모리에 둔다. */
@Component
public class Caches {
    /** 도메인:채팅방 id → 채팅방. */
    final TtlCache<String, ChatRoom> rooms = new TtlCache<>();
    /** 답 id → 가린 개인정보의 원래 값. */
    final TtlCache<String, Map<String, String>> piiOriginals = new TtlCache<>();
    /** 계정 id → 이번 달 남은 사용량. */
    final TtlCache<Long, Long> quotaRemaining = new TtlCache<>();
}
