# 요청 추적기 (request-tracer)

사용자 요청 하나가 브라우저 → 웹 서버 → AI 서버 → LLM 을 거치는 동안 어디서 얼마나 걸렸는지 한 화면에 보여 주고, 느린 구간과 오류에 원인을 자동으로 붙이는 사내 설치형 추적 도구다. 추적 데이터는 회사 밖으로 나가지 않는다.

- 서버·언어와 무관한 표준(OpenTelemetry)으로 추적 번호를 이어서, 팀마다 따로 보던 로그를 한 타임라인으로 본다
- LangChain 에이전트의 LLM 호출·도구·도구 안 LLM 을 구간으로 만들고 토큰·첫 토큰 시간·생성 속도를 남긴다
- 실제로 겪은 지연 14가지를 규칙으로 만들어 원인 카드로 보여 준다(예: "도구 결과 반환 전 저장 대기 15.20초")
- 프롬프트·답변·첨부 원문은 기본으로 저장하지 않고, 이메일·전화번호·주민등록번호·API 키 모양의 값은 저장 전에 지운다

## 구조

```
[demo-front] 브라우저 OTel ──┐
[demo-spring] Java agent ────┼─ OTLP ─> [Collector] ─> [Jaeger]
[AI 서버] reqtrace(Python) ──┘        (민감 값 지우기)     │
                                                          ▼
                     [web 화면] <── [analyzer API] ── 조회 모듈
                                      ├ 원인 규칙 14개 + 평소 값
                                      ├ 오류 묶기 · 데이터 보안 · 서비스 지도 · 회차 비교
                                      └ 모델 서버 상태(지표 또는 trace 기반 추정)
```

| 폴더 | 내용 |
|---|---|
| `instrumentation/python/reqtrace` | LangChain `astream_events(v2)` 이벤트를 OpenTelemetry span 으로 바꾸는 패키지. FastAPI 자동 계측 설정, 구간 헬퍼, 원인 재현 스위치 |
| `analyzer` | 분석 API(FastAPI). Jaeger 조회 모듈, 원인 규칙, 집계. `web/` 화면도 같이 내려준다 |
| `web` | 분석 화면 7개(요청 목록, 요청 한 건, 오류, 데이터 보안, 서비스 지도, 회차 비교, 현황). 의존성 없는 HTML+JS |
| `deploy` | Collector·Jaeger 설정과 시작·종료 스크립트. docker 없이 실행 파일로 띄운다 |
| `demo-spring`, `demo-front`, `demo-files` | 추적 번호가 이어지는 것을 보여 주는 시연용 웹 서버와 브라우저 화면 |
| `scripts/e2e_faults.sh` | 원인 재현 스위치마다 요청을 보내 기대한 원인이 뜨는지 확인 |

## 화면

| 화면 | 보여 주는 것 |
|---|---|
| 요청 목록 | 응답 시간 분포(원인 걸린 요청 강조), 느린 것·오류·원인 필터 |
| 요청 한 건 | 추적 요약, 미니맵, 실행 트리와 타임라인, 원인 카드, 같은 시각 모델 서버 상태 |
| 오류 | 같은 종류 오류 묶음, 발생 추이, 오류가 이어진 경로, 도구가 결과로 넘긴 오류 |
| 데이터 보안 | 외부 모델·웹 검색으로 나간 호출, 저장 전에 지운 민감 값 개수(요청 단위 집계만) |
| 서비스 지도 | 서버 간 평균 지연과 원인 걸린 요청 비율 |
| 회차 비교 | 같은 요청 여러 건을 구간별로 나란히 |
| 현황 | 서비스별 지연·오류율, 규칙별 발생 수 |

화면 위쪽에서 "평소" 기준을 고른다: 기간(1시간-30일 또는 시작~끝 직접 입력), 비교 묶음(같은 구간 + 같은 요청 경로·모델·첨부 형식을 겹쳐 선택), 읽는 추적 수. 표본이 5개 미만이면 조건을 하나씩 풀어 넓은 묶음으로 비교하고, 실제로 쓴 기준을 원인 카드에 적는다.

## 원인 규칙

| 규칙 | 걸리는 조건 |
|---|---|
| R1 생성 속도 저하 | 출력 50토큰 이상인 LLM 호출의 초당 토큰이 평소의 70% 미만 |
| R2 저장 대기 | 도구 안 마지막 LLM 이 끝난 뒤 도구가 끝날 때까지 2초 이상 비고, 그 사이 저장소 쓰기가 있음 |
| R3 모델 서버 대기열 | 첫 토큰까지 시간이 예상의 3배 이상이고 같은 시각 대기 요청이 있음 |
| R4 큰 파일 파싱 | 파싱이 MB 당 평소의 3배 이상이거나 10초 이상 |
| R5 답 붙잡기 | 마지막 LLM 이 끝나고 사용자에게 첫 조각이 나가기까지 1초 이상 |
| R6 답 되돌림 | 답변 근거 확인이 답을 되돌린 이벤트가 있음(횟수와 늘어난 시간 표시) |
| R7 첫 응답 없음 | LLM 호출이 첫 토큰 없이 타임아웃 |
| R8 도구 반복 실패 | 같은 도구가 2번 이상 실패하고 실패 시간이 요청의 30% 이상 |
| R9 모델 한도 초과 | context length 오류와 직전 도구 결과 크기 |
| R10 에이전트 준비 지연 | 준비 구간이 평소의 5배 이상 |
| C1 느린 DB 쿼리 | 500ms 이상, 또는 100ms 이상이면서 평소의 5배 이상 |
| C2 외부 호출 대기 | 외부 호출이 부모 구간 시간의 50% 이상 |
| C3 평소보다 느림 | 같은 구간 평소 중앙값의 3배 이상(표본 5개 이상일 때만) |
| C4 오류 연쇄 | 자식 구간 오류가 요청 오류로 이어진 경로 |

임계값은 `analyzer/tracer/rules/config.yaml` 에 있다.

## 실행

docker 없이 한 대에서 띄운다. 바이너리는 `.tools/` 에만 받는다.

```bash
deploy/fetch_tools.sh                 # Jaeger 2.23.0, otelcol-contrib 0.166.0, Java agent 2.34.0, JDK 21
deploy/start.sh                       # Collector(4317·4318) + Jaeger(16686)
deploy/start.sh spring front          # 시연용 웹 서버(8102) + 브라우저 화면(8103)
analyzer/scripts/run.sh               # 분석 API + 화면(8104)
```

실제 AI 서버에 붙일 때는 연결 정보를 `deploy/local.env`(git 제외, `deploy/local.env.example` 참고)에 두고, 토큰·비밀번호는 실행할 때 입력한다.

```bash
deploy/start_spring_with_auth.sh
```

## AI 서버에 붙이기

```python
from reqtrace import SpanBuilder, setup_tracing

setup_tracing(app)                     # OTEL_TRACING_ENABLED=true 일 때만 동작

builder = SpanBuilder()
try:
    async for event in agent.astream_events(state, version="v2"):
        builder.observe(event)         # LLM·도구·도구 안 LLM 이 구간으로 남는다
        ...
finally:
    builder.close_all()
```

주요 환경 변수

| 변수 | 뜻 |
|---|---|
| `OTEL_TRACING_ENABLED` | `true` 일 때만 추적을 켠다 |
| `OTEL_EXPORTER_OTLP_ENDPOINT` | Collector 주소(기본 `http://127.0.0.1:4318`) |
| `TRACE_CONTENT_ENABLED` | `true` 일 때만 프롬프트 앞 200자를 싣는다(기본 꺼짐) |
| `TRACER_FAULTS_ENABLED` | `true` 일 때만 `X-Fault` 헤더의 원인 재현 스위치가 동작 |
| `JAEGER_QUERY_URL` | analyzer 가 읽는 Jaeger 주소(기본 `http://127.0.0.1:16686`) |
| `VLLM_METRICS_URL` | 모델 서버 `/metrics` 주소. 비우면 trace 안의 동시 LLM 호출 수로 추정 |
| `INTERNAL_LLM_PROVIDERS` | 사내 모델로 볼 제공자 이름(기본 `vllm,local`) |

## 테스트

```bash
cd analyzer && UV_PROJECT_ENVIRONMENT=$PWD/.venv uv run pytest -q
cd instrumentation/python && uv run pytest -q
scripts/e2e_faults.sh                 # 서버를 모두 띄운 뒤, 한 건씩 보낸다
```
