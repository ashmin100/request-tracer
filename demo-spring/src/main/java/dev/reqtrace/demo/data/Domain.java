package dev.reqtrace.demo.data;

import jakarta.persistence.Entity;
import jakarta.persistence.Id;
import jakarta.persistence.Table;

/** 도메인(회사 단위). */
@Entity
@Table(name = "domains")
public class Domain {

    @Id
    private Long id;
    private String name;

    protected Domain() {
    }

    public Long getId() {
        return id;
    }

}
