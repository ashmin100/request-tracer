package dev.reqtrace.demo.chat;

import java.util.Map;

/** 채팅방에 쌓인 인용 목록. 키는 인용 번호 문자열이다. */
final class Citations {

    private Citations() {
    }

    /** 지금까지 쓴 마지막 인용 번호. AI 서버가 다음 번호를 여기서부터 매긴다. */
    static int lastIndex(Map<String, ?> citations) {
        if (citations == null) {
            return 0;
        }
        int max = 0;
        for (String key : citations.keySet()) {
            try {
                max = Math.max(max, Integer.parseInt(key.trim()));
            } catch (NumberFormatException ignored) {
                // 숫자가 아닌 키는 번호 계산에서 뺀다.
            }
        }
        return max;
    }
}
