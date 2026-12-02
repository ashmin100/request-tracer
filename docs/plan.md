# 요청 추적기 구현 계획

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 브라우저 → 웹 서버 → 실제 AI 서버 → 사내 모델까지 한 추적 번호로 잇고, 원인 규칙 14개·오류 묶기·데이터 보안 집계를 화면 7개로 보여 주는 사내 설치형 요청 추적기를 오늘 24:00 전에 시연 가능하게 만든다.

**Architecture:** 각 서버는 OTLP 로 Collector 에만 보내고, Collector 가 Jaeger 에 저장한다. analyzer(FastAPI)는 Jaeger 조회 API 만 아는 조회 모듈로 trace 를 읽어 규칙 엔진·집계를 돌리고, web(정적 HTML+JS)을 같이 서빙한다. AI 서버는 aichatter 별도 worktree 에서 `RunTracker` 옆에 이벤트 → span 변환기를 붙인다.

**Tech Stack:** Python 3.11, uv, FastAPI, opentelemetry-sdk/exporter-otlp, pytest; Jaeger 2.23.0, otelcol-contrib 0.166.0, opentelemetry-javaagent 2.34.0; Spring Boot 3 + JDK 21(폴더 안에만); 브라우저 OTel(@opentelemetry/sdk-trace-web), 화면은 의존성 없는 HTML+JS.

**Spec:** `/src/aichatter-fastapi-web-ai/docs/research_notes/LangSmith_사내판/LangSmith_사내판_컨테스트_아이디어.md` (설계), 화면 목업 https://claude.ai/artifact/XK8Niso2vrhveBbVqX3R6H (원본 HTML: 아래 "화면 원본")

## Global Constraints

- 42 개발 컨테이너. docker·`docker compose` 쓰지 않는다. 바이너리는 `/src/request-tracer/.tools/` 에만 받는다(시스템 설치 금지, `/opt/venv` 에 패키지 설치 금지)
- 포트: Collector 4317(gRPC)·4318(HTTP), Jaeger UI·조회 16686, Jaeger OTLP 수신 14317·14318, AI 서버(worktree) 8101, Spring 8102, 시연 브라우저 8103, analyzer+web 8104. 8000(기존 aichatter)은 건드리지 않는다
- 서버는 Jaeger 로 직접 보내지 않고 Collector(`OTEL_EXPORTER_OTLP_ENDPOINT=http://127.0.0.1:4318`)로만 보낸다
- 프롬프트·답변·첨부 원문은 span 속성에 싣지 않는다. `TRACE_CONTENT_ENABLED=true` 일 때만 `app.prompt.preview`(앞 200자). 오류 메시지는 500자로 자른다
- span 이름·속성은 설계 문서 「데이터 모델」 그대로: `agent.prepare`, `agent.run`, `chat {model}`, `execute_tool {tool}`, `subagent {name}`, `parse {ext}`, `file.download`, `es.write`, `es.search`, `stream.hold`; GenAI 표준 `gen_ai.*` + 우리 것 `app.*`; 이벤트 `first_token`, `guard.retry`, `tool.error_swallowed`, `stream.first_chunk_to_user`
- 사내 모델 서버 `/metrics` 는 승인 전이라 읽지 않는다. `VLLM_METRICS_URL` 이 비면 analyzer 가 trace 안의 동시 LLM span 수로 "처리 중" 근사치를 만들고 화면에 "trace 기반 추정"이라 표시한다
- 데이터 보안 집계는 요청 단위만. 사용자 id·계정 단위 집계 금지
- 커밋: `git -c user.name=jaemin -c user.email=jaemin020403@mcloudoc.com commit`, 메시지 `type: 한국어 제목`, AI 생성 표시 금지. push 금지
- AI 서버 worktree 는 develop_104 로 올리지 않는다. 원인 재현 스위치는 `TRACER_FAULTS_ENABLED=true` 일 때만 동작

## Review Focus

- SSE 스트림을 클라이언트가 중간에 끊음 → 루트·열린 span 이 모두 닫히고 Jaeger 에 남는다(AI 서버 Task A2 테스트)
- 같은 요청에서 도구 여러 개를 동시에 실행 → 각 도구 span 의 부모가 같은 메인 LLM 다음 단계로 맞게 붙는다(A2)
- Jaeger 가 꺼져 있거나 trace 가 아직 안 들어옴 → analyzer 는 500 이 아니라 빈 결과·"아직 수집 중" 상태를 준다(C1)
- 규칙 입력에 필요한 속성이 빠진 span(예: 토큰 없는 외부 모델) → 규칙이 예외 없이 건너뛴다(C2)
- 오류 메시지에 이메일·키 모양 값이 섞임 → 묶기 전에 지워지고 저장소에도 안 남는다(B1 Collector, C3)

---

## 공개 범위 (12-02 결정)

- `/src/request-tracer` 는 개인 GitHub 에 올린다. 회사 코드(aichatter)·서버 주소·내부 코드 이름·실제 로그를 넣지 않는다. 회사 쪽 연결 정보는 전부 환경 변수
- 그래서 AI 서버 계측의 본체(이벤트 → span 변환기, 재현 스위치, tracing 설정)는 request-tracer 의 범용 패키지 `instrumentation/python/reqtrace/` 로 만든다. LangChain `astream_events(v2)` 이벤트를 받는 어떤 에이전트에도 붙는 형태
- aichatter worktree 에는 그 패키지를 import 하는 연결 코드만 둔다(올리지 않음). 아래 갈래 A 의 파일 경로 중 `services/tracing/*` 는 `instrumentation/python/reqtrace/*` 로 읽고, 테스트도 request-tracer 쪽에 둔다
- worktree 서버는 ES 구조 변경 호출(인덱스 템플릿·ILM·인덱스 생성·매핑·설정)을 하지 않는다. 문서 쓰기만 허용

## 갈래 A: AI 서버 계측 (worktree `/src/wt-request-tracer`, 브랜치 `feature/request-tracer-otel`, develop_104 기준)

### Task A1: 실행 환경과 자동 계측

**Files:** Create `services/tracing/otel_setup.py`, `scripts/run_tracer_server.sh`; Modify `main.py`(앱 생성 직후 1줄), `pyproject.toml`(otel 의존성); Test `tests/request_tracer/test_otel_setup.py`

- [ ] worktree 안에 `uv sync` 로 `.venv` 를 따로 만든다(기존 `/opt/venv` 미사용). otel 패키지: `opentelemetry-sdk`, `opentelemetry-exporter-otlp-proto-http`, `opentelemetry-instrumentation-fastapi`, `opentelemetry-instrumentation-httpx`, `opentelemetry-instrumentation-requests`
- [ ] 실패 테스트: `setup_tracing(app, exporter=InMemorySpanExporter())` 뒤 `/healthz` 류 요청 1건 → SERVER span 1개, `service.name == "aichatter"`
- [ ] `setup_tracing(app, exporter=None) -> TracerProvider` 구현. `OTEL_TRACING_ENABLED` 가 true 가 아니면 아무것도 안 한다(기존 서버 동작 불변). gunicorn fork 뒤 초기화되도록 앱 생성 시점에서 호출
- [ ] `scripts/run_tracer_server.sh`: worktree `.venv` 로 uvicorn 1워커 `127.0.0.1:8101`, `OTEL_TRACING_ENABLED=true`, `OTEL_SERVICE_NAME=aichatter`
- [ ] 테스트 통과 → 커밋

### Task A2: 에이전트 이벤트 → span 변환기

**Files:** Create `services/tracing/span_builder.py`; Modify `services/deepagent/stream_service.py`(`run_tracker.observe(event)` 옆 1줄, generator `finally` 에 `close_all`); Test `tests/request_tracer/test_span_builder.py`

**Interfaces:** Produces `class SpanBuilder: observe(event: dict) -> None; mark(event_name: str, **attrs) -> None; close_all(error: BaseException | None = None) -> None`

- [ ] 실패 테스트(고정 이벤트 목록 → InMemorySpanExporter): 메인 `on_chat_model_start/stream/end` → `on_tool_start` → 도구 안 `on_chat_model_*` → `on_tool_end` 순서에서 트리 3층, `chat {model}` 에 `gen_ai.usage.input_tokens`·`output_tokens`·`app.llm.ttft_ms`·`first_token` 이벤트, 도구 안 LLM 에 `app.agent.layer == "in_tool"`
- [ ] 실패 테스트: `close_all(asyncio.CancelledError())` → 열린 span 모두 끝, status ERROR
- [ ] 실패 테스트: 같은 부모 아래 도구 2개 동시 시작·끝 → 둘 다 부모가 같음
- [ ] 실패 테스트: span 속성 어디에도 메시지 원문 문자열이 없다
- [ ] 구현: `run_id → span` 딕셔너리, 부모는 `parent_ids[-1]` 의 span context, 토큰은 `usage_metadata`
- [ ] 통과 → 커밋

### Task A3: 우리만의 구간과 이벤트

**Files:** Modify 사용량 저장(`services/llm/usage/save_usage.py` 의 ES 쓰기), 파일 내려받기·파싱 진입점, 답변 근거 확인 미들웨어(되돌림 지점), 답 붙잡기 지점, 도구 오류를 결과로 바꾸는 미들웨어; Test `tests/request_tracer/test_custom_spans.py`

- [ ] 각 지점을 찾아 `es.write`(`app.es.target=usage`), `file.download`, `parse {ext}`(`app.file.ext/bytes/chars`), `stream.hold`, `guard.retry`(reason, retry_no), `tool.error_swallowed` 를 단다. 지점마다 기존 함수 1-3줄만 추가
- [ ] 테스트: 각 지점 함수를 직접 불러 span/이벤트가 생기는지
- [ ] 통과 → 커밋

### Task A4: 원인 재현 스위치

**Files:** Create `services/tracing/faults.py`; Modify A3 지점들; Test `tests/request_tracer/test_faults.py`

**Interfaces:** Produces `active_fault(request) -> str | None` (헤더 `X-Fault`, `TRACER_FAULTS_ENABLED=true` 일 때만)

- [ ] 값과 동작: `slow_llm`(스트림 조각마다 지연, 생성 속도 절반), `usage_wait`(es.write 전 15초), `big_parse`(파싱 12초), `hold`(최종 답 2초), `guard_retry`(되돌림 2번), `no_first_token`(첫 조각 전 130초 → 타임아웃), `tool_fail`(표 분석 3번 오류), `queue`(LLM 호출 전 7초 대기 + `app.llm.queue_wait_ms`)
- [ ] 테스트: 스위치 꺼짐이면 헤더가 있어도 None
- [ ] 통과 → 커밋

## 갈래 B: 수집 인프라와 시연 앞단 (`/src/request-tracer`)

### Task B1: Collector·Jaeger 실행

**Files:** Create `deploy/otelcol.yaml`, `deploy/jaeger.yaml`, `deploy/fetch_tools.sh`, `deploy/start.sh`, `deploy/stop.sh`

- [ ] `fetch_tools.sh`: Jaeger 2.23.0, otelcol-contrib 0.166.0, opentelemetry-javaagent 2.34.0, Temurin JDK 21 을 `.tools/` 에 받는다(sha256 확인 가능한 것은 확인)
- [ ] `otelcol.yaml`: OTLP 4317/4318(HTTP 수신 CORS `http://127.0.0.1:8103`, `http://localhost:8103`) → `attributes`/`transform` 로 `app.prompt.preview` 삭제(설정으로 끔), 이메일·전화·주민번호·API 키 모양 정규식을 속성 값에서 `[REDACTED]` 로 바꾸고 바꾼 개수를 `app.redacted.count` 로 → `otlp` exporter `127.0.0.1:14317`
- [ ] `jaeger.yaml`: 메모리 저장, OTLP 수신 14317/14318, UI·조회 16686
- [ ] `start.sh`/`stop.sh`: 각 프로세스를 `nohup` + pid 파일(`log/*.pid`)로
- [ ] 확인: `curl -s localhost:16686/api/services` 가 200, Collector 로 테스트 span 1개 보내 Jaeger 에서 보임

### Task B2: 시연용 Spring

**Files:** Create `demo-spring/` (Spring Boot 3, Gradle 또는 Maven wrapper)

- [ ] `POST /api/chat`: H2 에서 사용자 1건 조회(인증 흉내, `X-Fault: slow_db` 면 1초 쿼리) → AI 서버 `http://127.0.0.1:8101` 의 채팅 경로로 요청 전달(본문은 aichatter 요청 스키마 그대로, `es_server_url`·`file_server_url` 은 환경 변수), SSE 응답을 그대로 중계. `X-Fault` 헤더도 넘긴다
- [ ] `GET /files/**`: `demo-files/` 의 시연 첨부를 내려주는 파일 서버 역할(첨부 원본 경로)
- [ ] Java agent 로 실행: `OTEL_SERVICE_NAME=demo-spring`, `OTEL_EXPORTER_OTLP_ENDPOINT=http://127.0.0.1:4318`, 포트 8102. CORS 에 `traceparent`,`tracestate` 허용
- [ ] 확인: 브라우저 없이 curl 로 보낸 요청이 Jaeger 에서 demo-spring → aichatter 한 trace

### Task B3: 시연 브라우저 화면

**Files:** Create `demo-front/` (Vite 없이 esbuild 한 번 번들 또는 CDN UMD)

- [ ] 질문 입력, 시연 첨부 선택, 원인 재현 스위치 선택(드롭다운), fetch 스트리밍으로 답 표시
- [ ] 브라우저 OTel: document-load + fetch 계측, `propagateTraceHeaderCorsUrls` 에 8102, Collector 4318 로 전송, `service.name=demo-front`
- [ ] 8103 에서 정적 서빙
- [ ] 확인: 화면에서 보낸 질문 1건이 Jaeger 에서 demo-front → demo-spring → aichatter

## 갈래 C: analyzer (`/src/request-tracer/analyzer`, uv 프로젝트)

### Task C1: 조회 모듈과 trace 모델

**Files:** Create `analyzer/tracer/store.py`, `analyzer/tracer/model.py`; Test `analyzer/tests/test_store.py`, 고정 파일 `analyzer/tests/fixtures/jaeger_trace.json`

**Interfaces:** Produces
```python
class Span(BaseModel): span_id: str; parent_id: str | None; trace_id: str; name: str; service: str; kind: str; start_us: int; duration_us: int; attrs: dict[str, Any]; events: list[Event]; error: bool; error_message: str | None
class Trace(BaseModel): trace_id: str; spans: list[Span]   # root(), children(span_id), by_name(prefix)
class TraceStore(Protocol): async def get(trace_id) -> Trace | None; async def search(service, start_us, end_us, min_duration_us, error_only, limit) -> list[Trace]
class JaegerTraceStore(TraceStore)  # base_url = JAEGER_QUERY_URL (기본 http://127.0.0.1:16686)
```
- [ ] Jaeger 조회 API 는 실제 띄운 Jaeger 2.23.0 의 `/api/traces/{id}`·`/api/traces?service=` 응답으로 고정 파일을 만든 뒤 파싱 테스트(문서로만 판단하지 않는다)
- [ ] Jaeger 연결 실패 → `search` 는 빈 목록, `get` 은 None, 로그 경고 1줄

### Task C2: 원인 규칙 14개

**Files:** Create `analyzer/tracer/rules/` (규칙당 파일 1개), `analyzer/tracer/rules/config.yaml`(임계값), `analyzer/tracer/baseline.py`; Test `analyzer/tests/rules/test_<id>.py`

**Interfaces:** Produces `class Cause(BaseModel): span_id: str; rule_id: str; severity: Literal["high","mid","low"]; message: str; evidence: dict[str, Any]` / `def run_rules(trace: Trace, baseline: Baseline, metrics: list[MetricPoint]) -> list[Cause]`
- [ ] 규칙마다 "걸리는 trace / 안 걸리는 trace" 고정 데이터 테스트 먼저. 임계값·문구는 설계 문서 「원인 규칙」 표 그대로(R1 70%, R2 2초, R3 3배+대기>0, R4 MB당 3배 또는 10초, R5 1초, R6 연속 2번+되돌림, R7 첫 토큰 없음+타임아웃+이미지, R8 같은 도구 오류 2번+30%, R9 context length, R10 5배, C1 500ms 또는 5배, C2 50%, C3 3배, C4 오류 경로)
- [ ] `Baseline`: 같은 span 이름(+모델)의 최근 7일 중앙값, 표본 5개 미만이면 config 기본값
- [ ] 필요한 속성이 없으면 그 규칙은 건너뛴다(property-based-testing 으로 임의 span 트리에 예외 없음 확인)

### Task C3: 오류 묶기·데이터 보안·서비스 지도·비교 집계

**Files:** Create `analyzer/tracer/errors.py`, `security.py`, `service_map.py`, `compare.py`, `metrics.py`; Tests 같은 이름

**Interfaces:** Produces
```python
def fingerprint(message: str) -> str            # 숫자→<N>, 경로·URL→<path>, 따옴표 안→<val>, 이메일·키 모양 제거
class ErrorGroup(BaseModel): fingerprint: str; service: str; span_name: str; count: int; first_us: int; last_us: int; buckets: list[int]; swallowed: bool; rule_id: str | None; analysis: str; chain: list[str]; trace_ids: list[str]
class Egress(BaseModel): target: str; kind: Literal["llm","search","internal_llm"]; calls: int; chars_sent: int
class SecuritySummary(BaseModel): external_calls: int; internal_only_ratio: float; redacted: dict[str,int]; content_enabled: bool; egress: list[Egress]
class ServiceEdge(BaseModel): source: str; target: str; calls: int; avg_ms: float
class ServiceNode(BaseModel): name: str; calls: int; cause_ratio: float; error_ratio: float
class CompareRow(BaseModel): trace_id: str; started_us: int; total_ms: float; segments: dict[str, float]
class MetricPoint(BaseModel): ts_us: int; running: float; waiting: float; source: Literal["vllm","trace_estimate"]
```
- [ ] 외부 호출 판정: `gen_ai.provider.name`(또는 `gen_ai.system`) 이 사내 모델이 아니면 외부 LLM, 웹 검색 도구 span 은 search. 보낸 글자는 `app.request.chars` 속성 합(없으면 0, A3 에서 기록)
- [ ] fingerprint 테스트: `"context length 140213 > 131072"` 와 `"context length 150002 > 131072"` 가 같은 묶음

### Task C4: API

**Files:** Create `analyzer/tracer/api.py`, `analyzer/main.py`; Test `analyzer/tests/test_api.py`(가짜 TraceStore)

- [ ] 경로: `GET /api/traces`(목록: trace_id, started_us, root_name, service, total_ms, tokens_in, tokens_out, error, causes:[rule_id]), `GET /api/traces/{id}`(spans + causes + metrics), `GET /api/traces/{id}/causes`, `GET /api/errors`, `GET /api/security/egress`, `GET /api/service-map`, `POST /api/compare`, `GET /api/stats/spans`, `GET /api/metrics/llm`, `GET /api/overview`, `GET /healthz`. 응답 모델은 C1-C3 의 것
- [ ] `/` 에 `web/` 정적 파일 서빙. 포트 8104

## 갈래 D: 화면 (`/src/request-tracer/web`)

### Task D1: 화면 7개

**Files:** Create `web/index.html`, `web/app.js`, `web/styles.css`, `web/fixtures/*.json`

- [ ] 화면 원본(`docs/ui-mockup.html`, 아티팩트 사본)의 구성·색·컴포넌트를 그대로 옮긴다: 왼쪽 메뉴, 요청 한 건(추적 요약 줄·미니맵·실행 트리·오른쪽 원인/구간 상세·모델 서버 그래프), 요청 목록(분포 그래프+표), 오류, 데이터 보안, 서비스 지도, 회차 비교, 현황
- [ ] 데이터는 C4 API 를 부른다. `?fixtures=1` 이면 `web/fixtures/` 를 읽는다(C4 전에 화면 개발, 시연 백업)
- [ ] 빈 상태·Jaeger 수집 중·API 오류 상태를 화면마다 둔다
- [ ] 확인: 1280·390 폭, 밝은·어두운 테마 렌더 확인

## 통합 (메인 세션)

### Task E1: 끝에서 끝까지

- [ ] B1 → A1 서버 → B2 → C4 순으로 띄우고, 원인 재현 스위치마다 요청 1건 → `/api/traces/{id}/causes` 에 기대 규칙이 뜨는지 스크립트로 확인(`scripts/e2e_faults.sh`)
- [ ] 오류 화면·데이터 보안 화면에 실제 데이터가 차는지 확인
- [ ] 캡처·시연 영상·흐름도·신청서·AI 작성 비율(`git log --numstat`, 사람이 쓴 커밋은 `[manual]`)
