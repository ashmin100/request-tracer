package dev.reqtrace.demo.auth;

/** 로그인한 사용자. JwtAuthFilter 가 요청 속성 ATTRIBUTE 에 둔다. */
public record DemoPrincipal(long accountId, long domainId, String userType) {
    public static final String ATTRIBUTE = "demo.principal";
}
