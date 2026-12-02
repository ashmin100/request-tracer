package dev.reqtrace.demo.data;

import jakarta.persistence.Entity;
import jakarta.persistence.Id;
import jakarta.persistence.Table;

/** 서버 주소표. AI 서버 기본 주소를 여기서 찾는다. */
@Entity
@Table(name = "servers")
public class Server {

    @Id
    private Long id;
    private String serverType;
    private String baseUrl;

    protected Server() {
    }

    public String getBaseUrl() {
        return baseUrl;
    }

}
