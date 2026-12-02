package dev.reqtrace.demo.data;

import jakarta.persistence.Column;
import jakarta.persistence.Entity;
import jakarta.persistence.Id;
import jakarta.persistence.Table;

/** 도메인(회사 단위). */
@Entity
@Table(name = "Domain")
public class Domain {

    @Id
    private Long id;
    @Column(name = "domainName")
    private String name;

    protected Domain() {
    }

    public Long getId() {
        return id;
    }

}
