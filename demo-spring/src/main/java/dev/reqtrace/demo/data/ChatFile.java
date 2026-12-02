package dev.reqtrace.demo.data;

import jakarta.persistence.Entity;
import jakarta.persistence.Id;
import jakarta.persistence.Table;
import java.time.LocalDateTime;

/** 올려 둔 첨부. id 는 파일 서버의 file_id, filename 은 화면에 보이는 이름. */
@Entity
@Table(name = "chat_files")
public class ChatFile {

    @Id
    private String id;
    private Long domainId;
    private String filename;
    private String fileExt;
    private long fileSize;
    private LocalDateTime regDate;

    protected ChatFile() {
    }

    public ChatFile(String id, Long domainId, String filename, long fileSize) {
        this.id = id;
        this.domainId = domainId;
        this.filename = filename;
        int dot = filename.lastIndexOf('.');
        this.fileExt = dot > 0 ? filename.substring(dot + 1).toLowerCase() : "";
        this.fileSize = fileSize;
        this.regDate = LocalDateTime.now();
    }

    public String getId() {
        return id;
    }

    public String getFilename() {
        return filename;
    }

    public String getFileExt() {
        return fileExt;
    }

    public LocalDateTime getRegDate() {
        return regDate;
    }
}
