-- 인증 흉내용 사용자 표. 요청마다 1번 조회한다.
CREATE TABLE IF NOT EXISTS demo_user (
    user_key   VARCHAR(64) PRIMARY KEY,
    account_id BIGINT NOT NULL,
    domain_id  BIGINT NOT NULL
);
-- slow_db 재현용: 지정한 밀리초만큼 쉬고 0 을 돌려준다.
CREATE ALIAS IF NOT EXISTS SLEEP_MS FOR 'dev.reqtrace.demo.DbFunctions.sleepMs';
