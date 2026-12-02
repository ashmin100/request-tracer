package dev.reqtrace.demo.chat;

import dev.reqtrace.demo.auth.DemoPrincipal;
import java.util.Map;
import org.springframework.http.MediaType;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestAttribute;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestHeader;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RestController;
import reactor.core.publisher.Flux;

/** 채팅 SSE. 로그인 토큰은 JwtAuthFilter 가 확인하고 사용자를 요청 속성에 둔다. */
@RestController
@RequestMapping("/api/chat-agent")
public class ChatAgentController {

    private final ChatAgentService service;

    public ChatAgentController(ChatAgentService service) {
        this.service = service;
    }

    @PostMapping(value = "/stream", produces = MediaType.TEXT_EVENT_STREAM_VALUE)
    public Flux<Object> stream(@RequestAttribute(DemoPrincipal.ATTRIBUTE) DemoPrincipal me,
                               @RequestBody ChatAgentRequest request,
                               @RequestHeader(value = "X-Fault", required = false) String fault) {
        return service.chatStream(request, me, fault);
    }

    /** 생성 중인 답을 멈춘다. 다음 조각부터 중계하지 않는다. */
    @PostMapping("/stop/{answerId}")
    public Map<String, Object> stop(@PathVariable String answerId) {
        return Map.of("success", service.stop(answerId));
    }
}
