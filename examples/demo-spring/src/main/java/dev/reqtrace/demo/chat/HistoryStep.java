package dev.reqtrace.demo.chat;

import dev.reqtrace.demo.data.ChatFile;
import dev.reqtrace.demo.data.ChatFileRepository;
import dev.reqtrace.demo.data.ChatMessage;
import dev.reqtrace.demo.data.ChatMessageRepository;
import io.opentelemetry.instrumentation.annotations.SpanAttribute;
import io.opentelemetry.instrumentation.annotations.WithSpan;
import java.util.ArrayList;
import java.util.Collections;
import java.util.HashSet;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.Set;
import java.util.function.Function;
import java.util.stream.Collectors;
import org.springframework.http.HttpStatus;
import org.springframework.stereotype.Component;
import org.springframework.web.server.ResponseStatusException;

/** 이전 대화를 ES 에서 읽어 AI 서버의 messages[] 로 만든다. 첨부는 각 메시지의 metadata.files 로 붙인다. */
@Component
public class HistoryStep {

    /** messages 는 이전 대화 + 이번 질문, files 는 이번 질문의 첨부, historyFileIds 는 이전 질문에 붙었던 첨부. */
    public record History(List<Map<String, Object>> messages, List<ChatFile> files, List<String> historyFileIds) {
    }

    private final ChatMessageRepository messages;
    private final ChatFileRepository files;

    public HistoryStep(ChatMessageRepository messages, ChatFileRepository files) {
        this.messages = messages;
        this.files = files;
    }

    /** 브라우저가 고른 첨부(file_id 또는 표시 이름)를 첨부 표에서 찾는다. 표에 없는 값이 있으면 400. */
    private List<ChatFile> resolveFiles(long domainId, List<String> requested) {
        List<ChatFile> out = new ArrayList<>();
        for (String key : requested == null ? List.<String>of() : new java.util.LinkedHashSet<>(requested)) {
            ChatFile file = files.findById(key)
                    .filter(f -> f.getDomainId() == domainId)
                    .or(() -> files.findFirstByDomainIdAndFilename(domainId, key))
                    .orElseThrow(() -> new ResponseStatusException(HttpStatus.BAD_REQUEST, "첨부 목록에 없는 파일입니다"));
            out.add(file);
        }
        return out;
    }

    @WithSpan("chat.history")
    public History build(@SpanAttribute("app.chat_room_id") String chatRoomId, long domainId, String parentId,
                         String questionId, String question, List<String> requestedFiles) {
        List<ChatFile> currentFiles = resolveFiles(domainId, requestedFiles);
        List<Map<String, Object>> out = new ArrayList<>();
        List<String> historyFileIds = new ArrayList<>();
        List<ChatMessage> roomMessages = messages.findByChatRoomIdAndDomainIdAndUseStatus(chatRoomId, domainId, "used");
        for (ChatMessage m : chain(roomMessages, parentId)) {
            List<ChatFile> attached = m.getFileIds().isEmpty() ? List.of()
                    : files.findByDomainIdAndIdIn(domainId, m.getFileIds());
            attached.forEach(f -> historyFileIds.add(f.getId()));
            out.add(entry(m.role(), m.getContent(), m.getId(), attached));
        }
        out.add(entry("user", question, questionId, currentFiles));
        return new History(out, currentFiles, historyFileIds);
    }

    private static Map<String, Object> entry(String role, String content, String id, List<ChatFile> attached) {
        Map<String, Object> entry = new LinkedHashMap<>();
        entry.put("role", role);
        entry.put("content", content);
        entry.put("messagesId", id);
        if (!attached.isEmpty()) {
            entry.put("metadata", Map.of("files", attached.stream().map(HistoryStep::fileMeta).toList()));
        }
        return entry;
    }

    /** AI 서버는 첨부 목록을 file_id 가 아니라 사용자 메시지의 metadata.files 에서 만든다. */
    static Map<String, Object> fileMeta(ChatFile file) {
        Map<String, Object> meta = new LinkedHashMap<>();
        meta.put("id", file.getId());
        meta.put("direction", "upload");
        meta.put("filename", nameWithoutExt(file.getFilename(), file.getFileExt()));
        meta.put("fileExt", file.getFileExt());
        meta.put("regDate", file.getRegDate().toString());
        return meta;
    }

    /** AI 서버가 filename 과 fileExt 를 "이름.확장자" 로 합치므로, 이름 끝의 확장자는 떼고 보낸다. */
    private static String nameWithoutExt(String name, String ext) {
        boolean endsWithExt = ext != null && !ext.isEmpty()
                && name.toLowerCase(Locale.ROOT).endsWith("." + ext.toLowerCase(Locale.ROOT));
        return endsWithExt ? name.substring(0, name.length() - ext.length() - 1) : name;
    }

    /** parentId 에서 시작해 부모를 따라 올라간 뒤, 오래된 것부터 돌려준다. 순환이나 없는 부모에서 멈춘다. */
    static List<ChatMessage> chain(List<ChatMessage> roomMessages, String parentId) {
        Map<String, ChatMessage> byId = roomMessages.stream()
                .collect(Collectors.toMap(ChatMessage::getId, Function.identity(), (a, b) -> a));
        List<ChatMessage> out = new ArrayList<>();
        Set<String> visited = new HashSet<>();
        String current = parentId;
        while (current != null && visited.add(current)) {
            ChatMessage message = byId.get(current);
            if (message == null) {
                break;
            }
            out.add(message);
            current = message.getParentId();
        }
        Collections.reverse(out);
        return out;
    }
}
