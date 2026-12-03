package dev.reqtrace.demo.chat;

import java.util.List;

/** 채팅 요청 본문. fileIds 는 첨부 목록의 file_id 또는 표시 이름, parentChatMsgId 는 이어서 물을 때 직전 답의 id. */
public record ChatAgentRequest(String chatRoomId, String parentChatMsgId, String llmModelId, String messageData,
                               List<String> fileIds, List<String> docsBotIds, List<String> skills,
                               Boolean useWebSearch, Boolean useResearch, Long promptId, List<String> mcpIds) {
}
