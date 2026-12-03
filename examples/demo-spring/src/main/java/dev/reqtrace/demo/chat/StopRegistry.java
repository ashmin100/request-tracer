package dev.reqtrace.demo.chat;

import java.util.Map;
import java.util.concurrent.ConcurrentHashMap;
import org.springframework.stereotype.Component;

/** 생성 중인 답 목록. 정지 요청이 표시된 답은 중계를 멈춘다. */
@Component
public class StopRegistry {

    private final Map<String, Boolean> stopRequested = new ConcurrentHashMap<>();

    public void register(String answerId) {
        stopRequested.put(answerId, false);
    }

    public boolean requestStop(String answerId) {
        return stopRequested.replace(answerId, true) != null;
    }

    public boolean isStopRequested(String answerId) {
        return Boolean.TRUE.equals(stopRequested.get(answerId));
    }

    public void unregister(String answerId) {
        stopRequested.remove(answerId);
    }
}
