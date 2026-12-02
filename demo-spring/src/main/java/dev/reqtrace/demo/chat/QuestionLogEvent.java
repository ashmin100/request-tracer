package dev.reqtrace.demo.chat;

/** 질문 한 건이 들어왔다는 기록. 응답을 막지 않도록 비동기로 저장한다. */
public record QuestionLogEvent(long accountId, long domainId, String modelId) {
}
