package dev.reqtrace.demo;

import java.io.IOException;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.List;
import java.util.stream.Stream;
import org.springframework.core.io.FileSystemResource;
import org.springframework.core.io.Resource;
import org.springframework.http.ContentDisposition;
import org.springframework.http.HttpHeaders;
import org.springframework.http.MediaType;
import org.springframework.http.MediaTypeFactory;
import org.springframework.http.ResponseEntity;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.RestController;
import org.springframework.web.servlet.HandlerMapping;
import jakarta.servlet.http.HttpServletRequest;

/**
 * 시연 첨부 파일 서버. FILE_SERVER_URL(기본 http://127.0.0.1:8102/files) 아래 어떤 경로로 오든
 * 마지막 경로 조각을 파일 이름으로 보고 demo-files/ 에서 찾는다.
 * 예: /files/sales-q3.csv, /files/api/file/chats/download/sales-q3.csv
 */
@RestController
public class FileController {

    private final Path root;

    private final DemoSettings settings;

    public FileController(DemoSettings settings) {
        this.settings = settings;
        this.root = Path.of(settings.filesDir()).toAbsolutePath().normalize();
    }

    /** 시연 브라우저의 첨부 선택 목록. 실제 파일 서버 첨부(DEMO_REAL_FILES)가 있으면 그것만 보인다. */
    @GetMapping("/api/demo-files")
    public List<String> list() throws IOException {
        if (!settings.realFiles().isEmpty()) {
            return List.copyOf(settings.realFiles().keySet());
        }
        try (Stream<Path> files = Files.list(root)) {
            return files.filter(Files::isRegularFile)
                    .map(p -> p.getFileName().toString())
                    .filter(name -> !name.startsWith("."))
                    .sorted()
                    .toList();
        }
    }

    @GetMapping("/files/**")
    public ResponseEntity<Resource> download(HttpServletRequest request) {
        String path = (String) request.getAttribute(HandlerMapping.PATH_WITHIN_HANDLER_MAPPING_ATTRIBUTE);
        String name = path.substring(path.lastIndexOf('/') + 1);
        Path file = root.resolve(name).normalize();
        if (name.isEmpty() || !file.getParent().equals(root) || !Files.isRegularFile(file)) {
            return ResponseEntity.notFound().build();
        }
        MediaType type = MediaTypeFactory.getMediaType(name).orElse(MediaType.APPLICATION_OCTET_STREAM);
        return ResponseEntity.ok()
                .contentType(type)
                .header(HttpHeaders.CONTENT_DISPOSITION,
                        ContentDisposition.attachment().filename(name, java.nio.charset.StandardCharsets.UTF_8).build().toString())
                .body(new FileSystemResource(file));
    }
}
