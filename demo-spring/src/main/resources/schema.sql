-- 시연용 표. 실행할 때마다 메모리 H2 에 새로 만들고 DemoConfig 가 기본 행을 넣는다.
CREATE TABLE IF NOT EXISTS domains (
    id   BIGINT PRIMARY KEY,
    name VARCHAR(100)
);
CREATE TABLE IF NOT EXISTS accounts (
    id           BIGINT PRIMARY KEY,
    domain_id    BIGINT NOT NULL,
    user_type    VARCHAR(20),
    display_name VARCHAR(100),
    mem_search   BOOLEAN DEFAULT FALSE NOT NULL,
    mem_manage   BOOLEAN DEFAULT FALSE NOT NULL
);
CREATE TABLE IF NOT EXISTS ai_models (
    id                           VARCHAR(64) PRIMARY KEY,
    name                         VARCHAR(200) NOT NULL,
    classification               VARCHAR(20) NOT NULL,
    service_name                 VARCHAR(50),
    api_key                      VARCHAR(500),
    max_input_token              INT,
    max_output_token             INT,
    max_short_term_memory_token  INT,
    is_default                   BOOLEAN DEFAULT FALSE NOT NULL
);
CREATE TABLE IF NOT EXISTS compliance_policies (
    id           BIGINT AUTO_INCREMENT PRIMARY KEY,
    domain_id    BIGINT NOT NULL,
    name         VARCHAR(100) NOT NULL,
    policy_value VARCHAR(2000)
);
CREATE TABLE IF NOT EXISTS system_preferences (
    id         BIGINT AUTO_INCREMENT PRIMARY KEY,
    domain_id  BIGINT NOT NULL,
    name       VARCHAR(100) NOT NULL,
    pref_value VARCHAR(2000)
);
CREATE TABLE IF NOT EXISTS servers (
    id          BIGINT PRIMARY KEY,
    server_type VARCHAR(20) NOT NULL,
    base_url    VARCHAR(500) NOT NULL
);
CREATE TABLE IF NOT EXISTS chat_rooms (
    id         VARCHAR(64) PRIMARY KEY,
    domain_id  BIGINT NOT NULL,
    account_id BIGINT NOT NULL,
    title      VARCHAR(500),
    citations  CLOB,
    reg_date   TIMESTAMP
);
CREATE TABLE IF NOT EXISTS chat_messages (
    id               VARCHAR(64) PRIMARY KEY,
    chat_room_id     VARCHAR(64) NOT NULL,
    domain_id        BIGINT NOT NULL,
    parent_id        VARCHAR(64),
    role             VARCHAR(20) NOT NULL,
    content          CLOB,
    file_ids         VARCHAR(2000),
    research_task_id VARCHAR(100),
    reg_date         TIMESTAMP
);
CREATE INDEX IF NOT EXISTS chat_messages_room ON chat_messages (chat_room_id, domain_id);
CREATE TABLE IF NOT EXISTS chat_files (
    id        VARCHAR(200) PRIMARY KEY,
    domain_id BIGINT NOT NULL,
    filename  VARCHAR(500) NOT NULL,
    file_ext  VARCHAR(20),
    file_size BIGINT DEFAULT 0 NOT NULL,
    reg_date  TIMESTAMP
);
CREATE TABLE IF NOT EXISTS token_quotas (
    account_id    BIGINT PRIMARY KEY,
    monthly_limit BIGINT NOT NULL,
    used          BIGINT DEFAULT 0 NOT NULL
);
CREATE TABLE IF NOT EXISTS usage_logs (
    id         BIGINT AUTO_INCREMENT PRIMARY KEY,
    account_id BIGINT NOT NULL,
    domain_id  BIGINT NOT NULL,
    kind       VARCHAR(20) NOT NULL,
    model_id   VARCHAR(64),
    reg_date   TIMESTAMP
);
-- slow_db 재현용: 지정한 밀리초만큼 쉬고 0 을 돌려준다.
CREATE ALIAS IF NOT EXISTS SLEEP_MS FOR 'dev.reqtrace.demo.DbFunctions.sleepMs';
