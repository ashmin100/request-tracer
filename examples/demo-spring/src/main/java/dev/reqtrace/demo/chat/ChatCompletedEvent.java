package dev.reqtrace.demo.chat;

import dev.reqtrace.demo.data.AiModel;
import java.util.List;
import java.util.Map;

/** 답이 끝났을 때 저장·제목·사용량 처리를 넘기는 이벤트. firstTurn 이면 채팅방 제목을 만든다. */
public record ChatCompletedEvent(long accountId, long domainId, String chatRoomId, String parentId,
                                 String questionId, String question, List<String> questionFileIds,
                                 String answerId, String answer, String researchTaskId,
                                 Map<String, Object> citations, AiModel model, boolean firstTurn) {
}
