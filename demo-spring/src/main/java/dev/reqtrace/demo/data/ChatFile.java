package dev.reqtrace.demo.data;

import java.time.OffsetDateTime;
import org.springframework.data.annotation.Id;
import org.springframework.data.elasticsearch.annotations.DateFormat;
import org.springframework.data.elasticsearch.annotations.Document;
import org.springframework.data.elasticsearch.annotations.Field;
import org.springframework.data.elasticsearch.annotations.FieldType;
import org.springframework.data.elasticsearch.annotations.WriteTypeHint;

/** 올려 둔 첨부(ES). id 는 파일 서버의 file_id, filename 은 화면에 보이는 이름. */
@Document(indexName = ChatFile.INDEX, createIndex = false, writeTypeHint = WriteTypeHint.FALSE)
public class ChatFile {

    public static final String INDEX = "reqtrace-demo-chatpromptanswerfiles";

    @Id
    @Field(type = FieldType.Keyword)
    private String id;
    @Field(name = "domain_id", type = FieldType.Long)
    private Long domainId;
    @Field(name = "actionType", type = FieldType.Keyword)
    private String actionType;
    @Field(name = "fileName", type = FieldType.Keyword)
    private String filename;
    @Field(type = FieldType.Keyword)
    private String fileExt;
    @Field(type = FieldType.Long)
    private long fileSize;
    @Field(type = FieldType.Date, format = DateFormat.strict_date_optional_time_nanos)
    private OffsetDateTime regDate;

    protected ChatFile() {
    }

    public ChatFile(String id, Long domainId, String filename, long fileSize) {
        this.id = id;
        this.domainId = domainId;
        this.actionType = "upload";
        this.filename = filename;
        int dot = filename.lastIndexOf('.');
        this.fileExt = dot > 0 ? filename.substring(dot + 1).toLowerCase() : "";
        this.fileSize = fileSize;
        this.regDate = OffsetDateTime.now();
    }

    public String getId() {
        return id;
    }

    public Long getDomainId() {
        return domainId;
    }

    public String getFilename() {
        return filename;
    }

    public String getFileExt() {
        return fileExt;
    }

    public OffsetDateTime getRegDate() {
        return regDate;
    }
}
