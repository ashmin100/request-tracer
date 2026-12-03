-- 시연용 표. 실행할 때마다 메모리 H2 에 새로 만들고 DemoConfig 가 기본 행을 넣는다.
-- 표·열 이름은 실제 서비스 엔티티를 따르고, 열은 시연에 쓰는 것만 둔다.
-- 채팅방·메시지·첨부·사용 기록은 실제처럼 ES 에 둔다(reqtrace-demo-* 색인).
CREATE TABLE IF NOT EXISTS Domain (
    id         BIGINT PRIMARY KEY,
    domainName VARCHAR(100)
);
CREATE TABLE IF NOT EXISTS Account (
    id        BIGINT PRIMARY KEY,
    domain_id BIGINT NOT NULL,
    userType  VARCHAR(20),
    userName  VARCHAR(100)
);
CREATE TABLE IF NOT EXISTS accountsettings (
    account_id          BIGINT PRIMARY KEY,
    memoryEnabled       BOOLEAN DEFAULT FALSE NOT NULL,
    memorySearchEnabled BOOLEAN DEFAULT FALSE NOT NULL,
    memorySaveEnabled   BOOLEAN DEFAULT FALSE NOT NULL
);
CREATE TABLE IF NOT EXISTS AiModel (
    id                  VARCHAR(64) PRIMARY KEY,
    modelName           VARCHAR(200) NOT NULL,
    modelClassification VARCHAR(20) NOT NULL,
    serviceName         VARCHAR(50)
);
CREATE TABLE IF NOT EXISTS AiModelSpec (
    id                      BIGINT PRIMARY KEY,
    aiModel_id              VARCHAR(64) NOT NULL UNIQUE,
    maxInputToken           INT,
    maxOutputToken          INT,
    maxShortTermMemoryToken INT
);
CREATE TABLE IF NOT EXISTS CompliancePolicy (
    id        BIGINT AUTO_INCREMENT PRIMARY KEY,
    domain_id BIGINT NOT NULL,
    name      VARCHAR(100) NOT NULL,
    value     VARCHAR(2000)
);
CREATE TABLE IF NOT EXISTS SystemPreferences (
    id           BIGINT AUTO_INCREMENT PRIMARY KEY,
    domain_id    BIGINT NOT NULL,
    settingName  VARCHAR(100) NOT NULL,
    settingValue VARCHAR(2000)
);
CREATE TABLE IF NOT EXISTS Server (
    id         BIGINT PRIMARY KEY,
    serverType VARCHAR(30) NOT NULL,
    role       VARCHAR(10) NOT NULL,
    address    VARCHAR(500) NOT NULL,
    useHttps   VARCHAR(2) NOT NULL
);
CREATE TABLE IF NOT EXISTS TokenLimitPerTarget (
    id         BIGINT PRIMARY KEY,
    domain_id  BIGINT NOT NULL,
    target_id  BIGINT NOT NULL,
    targetType VARCHAR(20) NOT NULL,
    limitQuota BIGINT NOT NULL
);
-- slow_db 재현용: 지정한 밀리초만큼 쉬고 0 을 돌려준다.
CREATE ALIAS IF NOT EXISTS SLEEP_MS FOR 'dev.reqtrace.demo.DbFunctions.sleepMs';
