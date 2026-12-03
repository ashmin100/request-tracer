package dev.reqtrace.demo.data;

import jakarta.persistence.Column;
import jakarta.persistence.Entity;
import jakarta.persistence.Id;
import jakarta.persistence.Table;

/** 서버 주소표. AI 서버 기본 주소를 여기서 찾는다. 주소는 프로토콜(useHttps)과 나머지(address)로 나눠 둔다. */
@Entity
@Table(name = "Server")
public class Server {

    /** 같은 종류 서버가 여럿일 때 주소로 쓰는 서버. */
    public static final String MASTER = "MASTER";

    @Id
    private Long id;
    @Column(name = "serverType")
    private String serverType;
    @Column(name = "role")
    private String role;
    @Column(name = "address")
    private String address;
    @Column(name = "useHttps")
    private String useHttps;

    protected Server() {
    }

    public String getBaseUrl() {
        return ("y".equals(useHttps) ? "https://" : "http://") + address;
    }

}
