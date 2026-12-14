<p align="center">
  <img src="docs/readme/logo.png" width="150" alt="Tracer 로고">
</p>

<h1 align="center">Tracer</h1>

<p align="center">
  <b>AI 서비스 지연·오류 추적과 보안 점검</b><br>
  사내 AI 서비스를 위한 요청 단위 관측 도구
</p>

<p align="center">
  <a href="https://request-tracer-site.vercel.app"><img alt="라이브 데모" src="https://img.shields.io/badge/%EB%9D%BC%EC%9D%B4%EB%B8%8C_%EB%8D%B0%EB%AA%A8-%EC%97%B4%EA%B8%B0-0f766e?style=flat-square"></a>
  <a href="https://claude.ai/artifact/XK8Niso2vrhveBbVqX3R6H"><img alt="설명 페이지" src="https://img.shields.io/badge/%EC%84%A4%EB%AA%85_%ED%8E%98%EC%9D%B4%EC%A7%80-%EB%B3%B4%EA%B8%B0-334155?style=flat-square"></a>
  <img alt="Python 3.11" src="https://img.shields.io/badge/Python-3.11-3776AB?style=flat-square&logo=python&logoColor=white">
  <img alt="OpenTelemetry" src="https://img.shields.io/badge/OpenTelemetry-OTLP-425CF8?style=flat-square&logo=opentelemetry&logoColor=white">
  <img alt="Jaeger 2.23.0" src="https://img.shields.io/badge/Jaeger-2.23.0-60D0E4?style=flat-square">
  <img alt="FastAPI" src="https://img.shields.io/badge/FastAPI-analyzer-009688?style=flat-square&logo=fastapi&logoColor=white">
</p>

<p align="center">
  <a href="#주요-기능">주요 기능</a> ·
  <a href="#화면-둘러보기">화면</a> ·
  <a href="#동작-구조">동작 구조</a> ·
  <a href="#원인-규칙-17개">원인 규칙</a> ·
  <a href="#회사-밖으로-나간-호출-판정">회사 밖 호출 판정</a> ·
  <a href="#취약점-자료osv">취약점 자료</a> ·
  <a href="#빠른-시작">빠른 시작</a> ·
  <a href="#도입-방법">도입 방법</a> ·
  <a href="#데이터-처리">데이터 처리</a> ·
  <a href="#테스트">테스트</a>
</p>

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/readme/hero-dark.webp">
  <source media="(prefers-color-scheme: light)" srcset="docs/readme/hero-light.webp">
  <img alt="요청 한 건 화면. 브라우저, 웹 서버, AI 서버, 사내 모델 호출이 하나의 타임라인으로 이어지고 오른쪽에 원인 카드가 붙어 있다" src="docs/readme/hero-light.webp" width="100%">
</picture>

<p align="center"><sub>요청 한 건 화면. 브라우저부터 사내 모델 호출까지 하나의 추적 번호로 이어지고, 원인 카드가 근거 수치와 함께 붙습니다.</sub></p>

Tracer 는 사용자 요청 하나가 브라우저, 웹 서버, AI 서버, 언어 모델을 거치는 동안 어디서 얼마나 걸렸고 왜 실패했는지 한 화면에 보여 줍니다. 널리 쓰이는 탐지 기준에 실제로 겪은 지연과 실패를 더한 17개 규칙으로 원인을 자동으로 붙이고, 추적 기록은 회사 밖으로 나가지 않습니다.

## 주요 기능

- **하나의 타임라인** · 서버·언어와 무관한 OpenTelemetry 표준으로 추적 번호를 이어, 서버마다 따로 보던 기록을 한 줄로 봅니다. LangChain 에이전트의 모델 호출, 도구, 도구 안의 모델 호출이 구간으로 남고 토큰·첫 토큰 시간·생성 속도가 붙습니다.
- **원인 자동 판정** · 17개 규칙이 "도구 결과 반환 전 저장 대기 15.08초"처럼 원인 이름과 근거 수치를 카드로 보여 줍니다. 무엇을 "평소"로 볼지(기간, 비교 묶음, 읽는 추적 수)는 화면에서 고르고, 바꾸면 바로 다시 계산합니다.
- **진행 중인 요청과 서버 로그** · 끝나지 않은 요청도 지금 어느 구간에 있는지 보이고, 요청을 열면 그 요청 동안 서버가 남긴 로그 줄을 바로 옆에서 봅니다.
- **데이터 보안** · 회사 밖으로 나간 호출(외부 모델, 웹 검색, 웹 페이지 읽기)과 저장 전에 지운 민감 값을 요청 단위로 세고, 요청마다 위험 등급을 붙입니다.
- **패키지 의존성** · 프로젝트가 쓰는 패키지의 의존 관계를 그래프로 보고, 알려진 취약점 공지를 패키지마다 붙입니다. 취약점은 받아 둔 자료로 대조해 외부에 요청하지 않습니다.
- **설치 전 스킬 점검** · Claude Code 스킬·플러그인을 설치하기 전에 파일을 읽어 위험 요소를 파일·줄 단위로 찾고, 업무별 추천 목록을 함께 보여 줍니다.

## 화면 둘러보기

### 요청 목록

응답 시간 분포에서 원인이 잡힌 요청은 빨간 막대로 표시됩니다. 서비스, 기간, 응답 시간, 오류, 원인, 사전 검사 결과로 걸러 내고 행마다 걸린 시간·토큰·원인 배지를 봅니다.

<img src="docs/readme/traces.webp" alt="요청 목록 화면. 응답 시간 분포 막대와 원인 배지가 붙은 요청 목록" width="100%">

### 진행 중인 요청

아직 끝나지 않은 요청은 3초마다 다시 읽어, 진행 중인 구간을 빗금 막대와 경과 시간("8.4s째")으로 보여 줍니다. 원인 규칙은 진행 중에도 먼저 판정해 「진행 중 판정」으로 표시하고, 요청이 끝나면 다시 판정합니다.

<img src="docs/readme/inprogress.webp" alt="진행 중인 요청 화면. 끝나지 않은 구간이 빗금 막대로 표시되고 원인 카드에 진행 중 판정 표시가 붙어 있다" width="100%">

### 요청별 서버 로그

로그를 따로 모아 두지 않고, 서버 로그 파일에서 그 요청의 줄만 찾아 시간순으로 붙입니다. 고른 구간 안에서 나온 줄은 강조되고, 지난 날짜의 보관 폴더도 찾습니다.

<img src="docs/readme/logs.webp" alt="요청 한 건 화면의 로그 탭. 요청 번호로 찾은 로그 줄이 구간 시각과 함께 나열되어 있다" width="100%">

<sub>진행 중인 요청과 서버 로그 화면은 시험용 고정 데이터로 그렸습니다.</sub>

### 오류

같은 종류의 오류를 메시지 모양으로 묶고, 오류가 어느 경로로 번졌는지 보여 줍니다. 도구가 오류를 예외로 던지지 않고 결과 글로 넘겨 화면에는 정상처럼 보인 경우도 따로 잡습니다.

- **세는 것.** 실패로 끝난 구간(오류가 부모로 번졌으면 처음 난 곳 하나)과, 도구가 예외 대신 결과 글로 넘긴 오류(`tool.error_swallowed` 표시)입니다. 사용자가 중단한 요청과 사전 검사 차단은 실패로 세지 않습니다.
- **묶는 기준.** 서비스·구간 이름·처리 방식과 오류 지문이 같으면 한 묶음입니다. 지문은 메시지의 숫자·경로·주소·따옴표 안 값을 자리표시로 바꾼 것이라 `timeout after 30s` 와 `timeout after 45s` 가 한 묶음이 됩니다.
- **자동 분석.** 묶음마다 건수와 요청 수, 3건 이상이 10분 안에 몰렸으면 그 간격, 잡힌 원인 규칙, 어느 도구 안에서 났는지를 문장으로 붙입니다.
- **오류가 이어진 경로.** 건마다 오류 구간에서 부모를 따라 맨 위 구간(요청 시작)까지 올라갑니다. 같은 묶음이라도 어느 도구 안에서 났는지, 어느 입구로 들어왔는지에 따라 경로가 다를 수 있어서, 경로마다 건수를 붙여 많은 순으로 보여 줍니다(3가지를 넘으면 나머지는 접음). 같은 주소가 서비스 경계 양쪽에 나오므로 「보낸 호출」·「받은 요청」으로 구분합니다.

<img src="docs/readme/errors.webp" alt="오류 화면. 오류 묶음 목록과 오류가 이어진 경로" width="100%">

### 데이터 보안

외부 모델·웹 검색·웹 페이지 읽기로 나간 호출과, 저장 전에 지운 민감 값(이메일, 전화번호, 주민등록번호, 비밀번호, API 키 모양)을 요청 단위로 셉니다. 사람 단위 집계는 만들지 않습니다. 위험 등급 기준은 설정 파일에서 정하고 화면에 그대로 보여 줍니다. 판정 기준은 [회사 밖으로 나간 호출 판정](#회사-밖으로-나간-호출-판정)에 있습니다.

<img src="docs/readme/security.webp" alt="데이터 보안 화면. 요약 숫자, 요청이 어디까지 갔는지 보여 주는 단계별 건수, 위험 등급 기준" width="100%">

### 패키지 의존성

프로젝트의 lock 파일과 설치 환경을 읽어 패키지 의존 관계를 그래프로 그리고, 받아 둔 OSV 취약점 자료와 대조해 보안 공지를 붙입니다. 「주변」 보기에서 패키지를 고르면 그 패키지를 가운데 두고 1-3단계까지 그리고, 점을 두 번 누르면 이웃을 더합니다. 패키지를 고르면 직접·간접 의존, 실행용·개발용, 설치 버전, 다른 프로젝트에서 쓰는 버전을 보여 줍니다. 목록은 「보안 공지」와 「공지 있는 패키지」 두 가지입니다. 위쪽 숫자 칸은 패키지 수(실행용, 설치 버전이 lock 파일과 다른 수), 공지 있는 패키지 수, 보안 공지 수(같은 공지의 다른 ID 는 한 건), 지난 실행 뒤 새로 생긴 공지 수, 분석한 커밋입니다. 분석은 따로 도는 depmap 이 하고, analyzer 는 `/api/deps/*` 요청을 그대로 넘깁니다.

취약점 자료를 받는 방법은 [취약점 자료(OSV)](#취약점-자료osv) 에 있습니다.

<img src="docs/readme/deps.webp" alt="패키지 의존성 화면. 위쪽 숫자 칸, litellm 을 가운데 둔 2단계 의존 그래프, 오른쪽에 버전과 요구 관계를 보여 주는 패키지 자세히 패널" width="100%">

### 서비스 지도

서비스를 요청 흐름 순서로 왼쪽에서 오른쪽에 놓고, 서비스 사이 선에 평균 시간과 호출 수를 적습니다. 외부 모델과 웹 검색 같은 회사 밖 대상은 오른쪽 「회사 밖」 구역에 모입니다. 고른 기간의 최근 요청 500건까지로 그립니다.

- **카드.** 서비스가 맡는 일 한 줄, 호출 수, 평균·p90, 느린 원인이 잡힌 비율, 에러율을 적습니다. 에러율 5% 이상이면 「문제」, 1% 이상이거나 느린 원인 비율이 20% 이상이면 「주의」가 이름 옆에 붙습니다.
- **바뀐 점.** 기간 안에 서비스 버전이 바뀌었으면 바뀌기 전·후를, 아니면 지난 같은 길이 기간과 비교합니다. 양쪽 다 호출이 20회 이상일 때, p90 이 1.5배 이상 늘면 「느려짐」, 에러율이 2%p 이상 오르면 「에러」 표시가 붙습니다.
- **보안과 패키지.** 그 서비스를 거친 요청 중 위험 높음·중간 요청 수와 회사 밖 호출 수, 패키지 의존성에서 이 서비스와 연결된 프로젝트가 있으면 보안 공지가 있는 패키지 수가 붙습니다. 카드를 누르면 데이터 보안·패키지 의존성 화면으로 가는 링크가 나옵니다.
- **주소로 거르기.** 카드를 누르면 그 서비스로 들어온 주소별 호출 수와 오래 걸린 구간이 나옵니다. 주소를 고르면 그 주소를 거친 요청만으로 지도를 다시 그립니다.
- **대표 흐름.** 가장 많이 들어온 주소의 요청 중 걸린 시간이 가운데인 요청 하나를 골라, 서비스 사이를 지나간 순서를 단계별로 짚습니다.

<img src="docs/readme/map.webp" alt="서비스 지도 화면. 브라우저, 웹 서버, AI 서버, DB, 사내 LLM, Elasticsearch, 파일 서버 카드가 흐름 순으로 이어져 있다" width="100%">

### 스킬 점검

GitHub 공개 저장소 주소나 zip 파일을 받아, 실행하지 않고 읽기만 해서 위험 요소를 찾습니다. 허용 도구의 Bash, 훅, MCP 서버, 스킬 본문의 `` !`명령` ``처럼 설치하면 확인 없이 실행되는 것을 맨 위에 모읍니다. 오른쪽은 10개 업무 분류별 추천 목록입니다. 같은 규칙 파일(29개 규칙)을 Claude Code 안의 `/skill-check` 스킬도 씁니다.

<img src="docs/readme/skills.webp" alt="스킬 점검 화면. 위험 높음·중간·낮음 건수와 확인 없이 실행되는 항목, 오른쪽에 업무별 추천 목록" width="100%">

이 밖에 같은 채팅방의 요청을 대화로 이어 보는 **대화**, 요청 목록에서 고른 여러 건을 구간별로 나란히 놓는 **여러 요청 비교**, 요청 수·응답 시간 p50·p90·원인 규칙별 발생 수·구간별 시간을 모은 **현황** 화면이 있습니다. 화면은 밝은·어두운 테마를 따르고, 데이터를 불러오는 동안 자리 골격을 먼저 그립니다.

---

## 동작 구조

```mermaid
flowchart LR
  subgraph apps["추적 대상"]
    B["브라우저<br/>OpenTelemetry JS"]
    W["웹 서버<br/>Java agent"]
    A["AI 서버<br/>reqtrace"]
  end
  B -- OTLP --> C
  W -- OTLP --> C
  A -- OTLP --> C
  C["Collector<br/>저장 전 민감 값 지우기"] --> J[("Jaeger<br/>디스크 30일 보관")]
  J --> Z["analyzer<br/>원인 규칙 17개 · 집계"]
  M["모델 서버 /metrics"] -. 선택 .-> Z
  L["서버 로그 파일"] -. 선택 .-> Z
  Z --> UI["web 화면"]
  D["depmap<br/>패키지 의존성 · 취약점 공지"] -. 별도 프로세스 .-> Z
```

각 서비스가 자기 작업의 시작·끝 시각을 직접 기록하고, 다른 서비스를 부를 때 추적 번호를 넘겨 한 요청의 기록을 잇습니다.

1. 서비스마다 붙인 계측(브라우저 OpenTelemetry JS, 웹 서버 Java agent, AI 서버 `reqtrace`)이 작업 하나의 시작·끝 시각과 결과를 구간(span)으로 남깁니다. 지연 시간은 이 시각으로 계산합니다.
2. 다른 서비스를 부를 때 계측이 추적 번호와 호출한 구간의 번호를 `traceparent` 헤더에 실어 보냅니다. 받는 쪽은 이 헤더를 읽어 자기 구간을 같은 추적의 자식으로 기록합니다. 헤더는 기록을 잇는 데만 쓰고, 시간은 재지 않습니다.
3. 각 서비스는 기록한 구간을 OpenTelemetry 표준 형식(OTLP)으로 Collector 에 보내고, Collector 는 Jaeger 에 저장합니다.
4. analyzer 는 추적 번호가 같은 구간을 부모·자식 순서로 모아 한 요청의 흐름으로 그리고, 원인 규칙을 적용합니다.

계측이 없는 호출은 구간이 남지 않아 화면에 나오지 않습니다. 자동 계측이 없는 클라이언트(예: Elasticsearch 공식 Python 클라이언트 8.12 이하)는 직접 감싸야 구간이 남습니다([AI 서버](#ai-서버python) 참고). 시각은 서비스마다 자기 시계로 재므로, 서버 시계가 어긋나면 구간 순서가 틀어집니다.

- AI 서버의 `reqtrace` 패키지가 모델·도구 호출을 구간으로 남깁니다. 채팅 경로는 LangChain `astream_events(v2)` 이벤트를, 이를 쓰지 않는 경로(`ainvoke` 그래프, 단일 모델 호출)는 LangChain 콜백을 구간으로 바꾸고, 그 밖의 단계는 구간 헬퍼로 감쌉니다. 구간을 열 때 표시 구간을 먼저 보내, 끝나지 않은 요청도 화면에 그려집니다.
- Collector 가 저장 전에 이메일·휴대전화·주민등록번호·비밀 키 이름의 값·알려진 키 모양을 지웁니다. analyzer 도 화면으로 내보내는 모든 문자열에 같은 규칙을 한 번 더 적용합니다.
- Collector 는 받은 기록을 Jaeger(14317)로 넘기고, Jaeger 는 디스크(`log/jaeger-data`)에 30일 보관합니다.
- analyzer 는 Jaeger 에서 추적을 읽어 원인 규칙과 집계를 계산하고, `web/` 화면을 같이 내려 줍니다. 모델 서버 지표 주소가 없으면 추적 안의 동시 호출 수로 모델 서버 상태를 추정합니다.
- 패키지 의존성 탭은 따로 도는 depmap(8110)에 요청을 넘깁니다. 의존성 분석이 추적 분석 응답을 늦추지 않도록 프로세스를 나눴습니다.

| 폴더 | 내용 |
|---|---|
| `instrumentation/python/reqtrace` | AI 서버 계측 패키지. FastAPI·httpx·requests 자동 계측, LangChain 이벤트 변환, 구간 헬퍼, 원인 재현 스위치 |
| `analyzer` | 분석 API(FastAPI). Jaeger 조회, 원인 규칙, 오류·보안·서비스 지도·로그·스킬 점검 API |
| `web` | 분석 화면. 의존성 없는 HTML·JS. `?fixtures=1` 이면 `web/fixtures` 의 고정 데이터로 표시 |
| `deploy` | Collector·Jaeger 설정과 받기·시작·종료 스크립트. docker 없이 실행 파일로 실행 |
| `depmap` | 패키지 의존성 분석 서버(FastAPI). lock 파일·설치 환경 읽기, OSV 취약점 대조, 그래프 그리기(`depmap/web/graph.js`). 대상 프로젝트는 `depmap/projects.toml` |
| `skills/skill-check` | Claude Code 안에서 쓰는 스킬 점검 스킬. analyzer 와 같은 규칙 파일 사용 |
| `examples` | 추적 번호가 브라우저부터 이어지는 것을 보여 주는 시연용 웹 서버(`demo-spring`)·브라우저 화면(`demo-front`)·첨부(`demo-files`), 원인 재현 점검(`e2e_faults.sh`) |
| `scripts` | 정적 데모 빌드(`build_site_demo.py`), 현황 화면 확인 표(`check_overview.py`), Jaeger 백업 다시 넣기(`import_jaeger_backup.py`), 정식 서비스 브랜치 동기화(`sync_service.sh`) |
| `site` | 라이브 데모(정적 사이트). 떠 둔 기록 데이터와 이를 돌려주는 가짜 API(`static-api.js`) |
| `intro` | 설명 페이지 원본 |

## 원인 규칙 17개

AI 서버 규칙 11개(R1-R11)와 서비스 공통 규칙 6개(C1-C6)입니다. 공통 규칙은 널리 쓰이는 탐지 기준을 따릅니다. 「같은 호출 반복」·「순서대로 기다린 호출」은 Sentry 성능 이슈 탐지의 기본값을, 「평소보다 느림」은 요청이 실제로 기다린 구간만 보도록 Uber CRISP 의 임계 경로 분석을 씁니다. AI 서버 규칙은 Deep Cowork 측정에서 찾은 원인입니다. 임계값은 [`analyzer/tracer/rules/config.yaml`](analyzer/tracer/rules/config.yaml) 에서 바꿉니다. "평소" 값과 비교할 기록이 5개보다 적으면 비교 조건을 하나씩 풀고, 그래도 모자라면 설정의 기본값을 쓰며, 실제로 쓴 기준을 원인 카드에 적습니다.

<details>
<summary><b>규칙별 조건 보기</b></summary>

| 규칙 | 걸리는 조건 | 등급 |
|---|---|---|
| R1 생성 속도 저하 | 출력 50토큰 이상인 모델 호출의 초당 토큰이 같은 모델 평소의 70% 미만 | 높음 |
| R2 저장 대기 | 도구 안 마지막 모델 호출이 끝난 뒤 도구가 끝날 때까지 2초 이상 비고, 그 사이 ES 쓰기가 있음 | 높음 |
| R3 모델 서버 대기열 | 첫 토큰 시간이 입력 크기로 예상한 값의 3배 이상이고, 같은 시각 대기 요청이 있음 | 중간 |
| R4 큰 파일 파싱 | 파싱이 MB 당 평소의 3배 이상이거나 10초 이상 | 중간 |
| R5 답 붙잡기 | 마지막 메인 모델 호출이 끝나고 사용자에게 첫 조각이 나가기까지 1초 이상 | 중간 |
| R6 답 되돌림 | 답변 근거 확인이 답을 버리고 모델을 다시 부른 이벤트가 있음(늘어난 시간 표시) | 높음 |
| R7 첫 토큰 없음 | 모델 호출이 첫 토큰 없이 타임아웃 | 높음 |
| R8 도구 오류 반복 | 한 요청에서 도구 오류 2번 이상, 오류 시간 합이 요청의 30% 이상 | 높음 |
| R9 모델 입력 한도 초과 | 모델 오류가 입력 길이 한도 초과이고, 직전 도구 결과 크기를 함께 표시 | 높음 |
| R10 에이전트 준비 지연 | 에이전트 준비 구간이 같은 서비스 평소 중앙값의 5배 이상 | 중간 |
| R11 도구가 오류를 결과로 넘김 | 도구는 정상으로 끝났는데 오류를 결과 글로 바꾼 이벤트가 있거나, 그 아래 파일·ES·HTTP 호출이 오류 또는 HTTP 4xx·5xx 로 끝남 | 높음 |
| C1 느린 DB 쿼리 | 500ms 이상, 또는 100ms 이상이면서 평소 중앙값의 5배 이상 | 중간 |
| C2 외부 호출 대기 | 추적되지 않는 곳으로 나간 HTTP 호출이 300ms 이상이고 부모 구간 시간의 50% 이상 | 낮음 |
| C3 평소보다 느림 | 임계 경로(요청이 끝나기까지 실제로 기다린 구간 사슬) 위의 구간이 200ms 이상이고 같은 이름 구간 평소 중앙값의 3배 이상(표본 5개 이상일 때만). 모델 호출은 R1·R3 이 맡음 | 낮음 |
| C4 오류 연쇄 | 자식 구간 오류가 부모 오류로 이어진 경로. 처음 난 오류에 표시 | 높음 |
| C5 같은 호출 반복 | 같은 부모 아래 같은 DB 쿼리(값만 다른 문장)나 같은 HTTP 호출이 겹치지 않고 6번 이상, 합계 50ms 초과. 모델 API 호출은 제외 | 중간 |
| C6 순서대로 기다린 호출 | 같은 부모 아래 서로 다른 HTTP 호출 3개 이상을 하나씩 기다려, 동시에 보냈다면 2초 이상 줄었을 때. DB 쿼리는 구간마다 30ms 이상, 줄일 시간 100ms 이상. 모델 API 호출은 제외 | 낮음 |

</details>

## 회사 밖으로 나간 호출 판정

데이터 보안 탭과 서비스 지도의 「회사 밖」 구역은 요청 안의 구간을 하나씩 보고 회사 밖으로 나간 호출인지 판정합니다.

| 구간 | 판정 |
|---|---|
| 모델 호출(`chat <모델>`) | 제공자(`gen_ai.provider.name`, 없으면 `gen_ai.system`)가 `INTERNAL_LLM_PROVIDERS`(기본 `vllm,local`)에 있으면 사내, 없거나 비어 있으면 회사 밖 |
| 도구 호출(`execute_tool <도구>`) | 이름이 `WEB_SEARCH_TOOLS`(웹 검색)·`URL_READ_TOOLS`(웹 페이지 읽기)에 맞으면 회사 밖 |
| 그 밖의 구간(일반 HTTP 호출 등) | 판정하지 않음 |

- 모델·도구 구간이 없으면 셀 대상이 없습니다. 모델을 HTTP 로 직접 부르는 곳은 `chat <모델>` 구간으로 감싸야 셉니다([모델·도구 호출 구간](#모델도구-호출-구간)).
- 보낸 양은 모델이면 보낸 글자 수(`app.request.chars`), 도구면 도구 인자 글자 수(`app.tool.args_chars`)로 셉니다.

### 사내 모델을 OpenAI 호환 클라이언트로 부를 때

제공자는 LangChain 이 알려 주는 값이라 `ChatOpenAI` 로 사내 vLLM 을 부르면 `openai` 가 되어 회사 밖으로 셉니다. 이때는 요청마다 실제 제공자를 넘깁니다.

```python
def provider_of(args, kwargs):
    cfg = kwargs["request"].llm_config
    model = (cfg.classifier_model or cfg.answer_model or "") if cfg else ""
    # deepcue 규칙: 모델 이름이 "/" 로 시작하면 사내 vLLM. None 이면 LangChain 값 그대로
    return {"provider_override": "vllm" if model.startswith("/") else None}

@trace_route("search.hybrid", builder_kwargs=provider_of)
```

### 위험 등급

요청마다 회사 밖 호출이 있었는지와 민감한 값이 있었는지로 등급을 매깁니다. 민감한 값은 Collector 가 저장 전에 지운 값의 수(`app.redacted.count`)와 사전 검사가 찾은 개인정보 수를 더한 것입니다. 기준은 `analyzer/tracer/rules/config.yaml` 의 `risk_levels` 에서 정합니다.

| 회사 밖 호출 | 민감한 값 | 기본 등급 |
|---|---|---|
| 있음 | 있음 | 높음 |
| 있음 | 없음 | 중간 |
| 없음 | 있음 | 중간 |
| 없음 | 없음 | 낮음 |

## 취약점 자료(OSV)

OSV 자료를 가져오는 방법은 세 가지입니다.

- 전체 묶음 받기: PyPI 공지 전부를 묶은 `all.zip`(약 39MB)을 받아 두고 안에서 대조
- 바뀐 공지만 받기: 바뀐 공지 목록(`modified_id.csv`)을 보고 그 공지만 받아 합침
- OSV API 에 묻기: 검사할 때마다 패키지 이름과 버전을 OSV 서버에 보냄

지금은 전체 묶음 받기를 씁니다. 철회·수정된 공지가 그대로 반영되고, 패키지 목록을 밖으로 보내지 않기 때문입니다. `python -m depmap.osv_update` 가 바뀌었을 때만 받고, MD5 와 읽기 확인을 통과한 파일만 바꿉니다(바로 전 파일은 `all.zip.prev`). 가장 최근 공지가 7일보다 오래됐거나 받기가 실패하면 화면 위쪽에 표시합니다. 받는 양을 줄여야 하면 바뀐 공지만 받기를, 늘 최신이 필요하면 OSV API 를 추후 검토할 수 있습니다(패키지 목록이 외부로 나가는 점은 함께 따짐).

---

## 빠른 시작

docker 없이 한 대에서 띄웁니다. 실행 파일은 `.tools/` 에만 받습니다.

```bash
deploy/fetch_tools.sh            # Jaeger 2.23.0, otelcol-contrib 0.166.0, Java agent 2.34.0, JDK 21
(cd depmap && .venv/bin/python -m depmap.osv_update)   # OSV 취약점 자료(약 39MB). 바뀌었을 때만 다시 받음
deploy/start.sh                  # Collector(4317·4318) + Jaeger(16686) + depmap(8110)
deploy/start.sh spring front     # 시연용 웹 서버(8102) + 브라우저 화면(8103)
analyzer/scripts/run.sh          # 분석 API + 화면 → http://127.0.0.1:8104
```

추적을 모으기 전에 화면만 보려면 `http://127.0.0.1:8104/?fixtures=1` 을 엽니다. 끌 때는 `deploy/stop.sh` 와 `analyzer/scripts/run.sh stop` 을 씁니다.

시연용 웹 서버는 채팅 기록을 쓸 시연 기록용 ES 주소(`DEMO_ES_URL`)가 있어야 뜹니다. `deploy/start.sh` 는 `deploy/local.env` 를 읽지 않으므로, 시연 웹 서버는 [examples/README.md](examples/README.md) 순서대로 `deploy/start_spring_with_auth.sh` 로 띄웁니다.

## 도입 방법

각 서비스가 실행 기록을 OpenTelemetry 표준(OTLP)으로 Collector 에 보내게 합니다. 서비스마다 `OTEL_SERVICE_NAME`(화면에 나올 서비스 이름)과 `OTEL_EXPORTER_OTLP_ENDPOINT`(Collector 주소, 예: `http://127.0.0.1:4318`)를 줍니다. 서비스 사이에는 추적 번호(`traceparent` 헤더)가 따라가서 한 요청으로 이어집니다.

| 서비스 | 붙이는 방법 | 코드 수정 |
|---|---|---|
| Java·Spring 웹 서버 | OpenTelemetry Java agent | 없음 |
| Python AI 서버 | `reqtrace` 패키지 | 앱을 만드는 곳 한 줄 + 모델 호출 지점 |
| 브라우저(선택) | OpenTelemetry JS fetch 계측 | 화면 진입점 |

### 웹 서버(Java·Spring)

```bash
OTEL_SERVICE_NAME=web-server \
OTEL_EXPORTER_OTLP_ENDPOINT=http://127.0.0.1:4318 OTEL_EXPORTER_OTLP_PROTOCOL=http/protobuf \
OTEL_METRICS_EXPORTER=none OTEL_LOGS_EXPORTER=none \
java -javaagent:.tools/opentelemetry-javaagent-2.34.0.jar -jar app.jar
```

들어오는 요청과 나가는 HTTP 호출이 구간으로 남고, 나가는 호출에 추적 번호가 붙습니다. agent 2.34.0 은 Java 8 이상에서 씁니다. `@Scheduled` 처럼 사용자 요청 없이 시작한 작업은 새 추적으로 시작합니다.

시작 명령을 바꾸기 어려우면(systemd 서비스, 컨테이너) 환경 변수로 붙입니다.

```bash
export JAVA_TOOL_OPTIONS="-javaagent:/opt/otel/opentelemetry-javaagent-2.34.0.jar"
```

위 `OTEL_*` 변수와 함께 서비스 환경에 둡니다(systemd 는 `Environment=`, 컨테이너는 환경 변수).

코드 수정 없이 남는 구간입니다.

| 구간 | 내용 |
|---|---|
| 들어오는 요청 | 브라우저·앱이 부른 API |
| AI 서버 호출 | 나가는 HTTP 호출. 추적 번호가 붙어 AI 서버 구간과 이어진다 |
| Elasticsearch | 공식 Java 클라이언트 호출. `db.system.name=elasticsearch` 로 남아 분석 화면이 ES 로 분류한다 |
| DB | JDBC 쿼리 |

ES·DB 서버에는 아무것도 설치하지 않습니다. 호출한 쪽(웹 서버·AI 서버)의 구간으로 보입니다.

### AI 서버(Python)

Python 3.11 이상. LangChain 을 쓰지 않으면 `[web]` 만 설치합니다.

```bash
pip install "<이 저장소>/instrumentation/python[web,langchain]"
```

```python
from reqtrace import setup_tracing

app = create_app()
setup_tracing(app)                     # OTEL_TRACING_ENABLED=true 일 때만 동작
```

이것만으로 FastAPI 로 들어오는 요청과 httpx·requests 로 나가는 호출이 남습니다. gunicorn 처럼 워커를 fork 하는 서버는 워커마다 앱을 만들 때 `setup_tracing` 을 불러야 합니다.

#### 모델·도구 호출 구간

모델·도구 집계, 토큰 수, 데이터 보안(회사 밖으로 나간 호출)은 `chat <모델>`·`execute_tool <도구>` 이름의 구간(OpenTelemetry 생성형 AI 규약)과 `gen_ai.*` 속성으로 셉니다. 자동 계측만으로는 모델 호출이 `POST /v1/chat/completions` 같은 HTTP 구간으로만 남으므로, 호출 방식에 맞는 방법을 하나 고릅니다.

**LangChain 에이전트를 스트리밍으로 돌릴 때(Deep Cowork)** — `astream_events` 이벤트를 넘깁니다.

```python
from reqtrace import start_builder

builder = start_builder()              # 추적이 꺼져 있으면 아무것도 안 하는 빈 builder
try:
    async for event in agent.astream_events(state, version="v2"):
        builder.observe(event)         # 모델 호출·도구·도구 안 모델 호출이 구간으로 남는다
        ...
except BaseException as e:
    builder.close_all(e)               # 열린 구간을 오류로 닫는다
    raise
else:
    builder.close_all()
```

**LangChain 모델을 직접 부를 때(deepcue)** — 경로 함수를 `trace_route` 로 감싸고, 모델 호출에 콜백을 넘깁니다. `invoke`·`ainvoke`·`astream` 모두 같습니다. `trace_route` 는 async 함수만 감쌉니다. 스트리밍 응답이면 본문을 다 보낸 뒤 구간을 닫습니다.

```python
from reqtrace import callback_handlers, trace_route

@router.post("/search/hybrid")
@trace_route("search.hybrid")
async def hybrid_search(request: HybridSearchRequest):
    ...
    result = llm.invoke(messages, config={"callbacks": callback_handlers()})
```

**LangChain 없이 부를 때** — 호출 지점을 `span()` 으로 감싸고 규약 속성을 직접 넣습니다.

```python
from reqtrace import span

with span("chat qwen3", {"gen_ai.request.model": "qwen3", "gen_ai.provider.name": "vllm"}) as s:
    resp = client.chat.completions.create(...)
    s.set_attribute("gen_ai.usage.input_tokens", resp.usage.prompt_tokens)
    s.set_attribute("gen_ai.usage.output_tokens", resp.usage.completion_tokens)
    s.set_attribute("app.request.chars", prompt_chars)   # 데이터 보안의 보낸 글자 수
```

사내 모델을 OpenAI 호환 클라이언트로 부르면 회사 밖 호출로 셉니다. 제공자를 지정하는 방법은 [회사 밖으로 나간 호출 판정](#회사-밖으로-나간-호출-판정)에 있습니다.

#### 자동으로 따라가지 않는 곳

- **스레드로 넘기는 작업.** 어느 요청의 일인지(추적 문맥)는 contextvars 에 있습니다. `asyncio.to_thread` 와 `contextvars.copy_context().run` 으로 넘기면 따라가지만, `ThreadPoolExecutor.submit`·`loop.run_in_executor(None, fn)`·`threading.Thread` 는 따라가지 않아 요청과 떨어진 별개 추적이 됩니다. 넘길 때 문맥을 복사합니다. 한 문맥을 여러 스레드가 동시에 쓸 수 없으므로 작업마다 따로 복사합니다.

  ```python
  futures = [executor.submit(contextvars.copy_context().run, work, item) for item in items]
  ```

- **결과 글로 넘긴 오류.** 도구가 실패를 예외 대신 결과 글로 바꿔 넘기면 구간은 정상으로 끝납니다. 그 자리에서 `tool_error_swallowed(도구 이름, 오류 종류)` 를 부르면 오류 화면에 「결과로 넘김」으로 잡힙니다. 오류 원문은 남기지 않고 종류만 넘깁니다.
- **별도 프로세스.** 프로세스 풀과 외부 프로그램(soffice 등)은 문맥을 나누지 않습니다. 부모 쪽에서 그 작업을 `span()` 으로 감싸 걸린 시간을 남깁니다.
- **자동 계측이 없는 클라이언트.** DB 드라이버 등은 `span()` 으로 직접 감쌉니다. Elasticsearch 공식 Python 클라이언트 8.12 이하는 `es.<동작>` 이름으로 감쌉니다(쓰기는 `es_write`). analyzer 는 이름이 `es.` 로 시작하거나 `db.system` 이 `elasticsearch` 인 구간만 Elasticsearch 로 셉니다. Elasticsearch 공식 Python 클라이언트는 8.13.0 부터 자체 OpenTelemetry 계측이 들어 있어 `setup_tracing` 뒤에 따로 할 일이 없습니다.

#### 서비스별 적용

| | Deep Cowork | deepcue |
|---|---|---|
| 웹 서버 | Spring, Java agent | Spring Boot 2.7·Java 11, Java agent |
| AI 서버 실행 | gunicorn 워커 여러 개 → 워커마다 `setup_tracing` | uvicorn 한 프로세스 → `create_app()` 뒤 한 곳 |
| 모델 호출 | 채팅은 LangChain 에이전트 스트리밍 → `SpanBuilder`, 문서봇·학습 등 나머지 경로는 콜백 방식 | `ChatOpenAI`·`ChatGoogleGenerativeAI` 직접 호출 두 곳(`invoke`, `astream`) → 콜백 방식. VLM 추출의 `requests.post` 세 곳은 LangChain 을 거치지 않아 `span("chat <모델>")` 으로 직접 |
| 사내 모델 구분 | 요청의 모델 분류로 `provider_override` | 모델 이름이 `/` 로 시작하면 사내 vLLM → `provider_override` |
| Elasticsearch | 공식 클라이언트 8.12 → `es.*` 구간 직접 | 공식 클라이언트 8.13 → 자체 계측 |
| 스레드 | `asyncio.to_thread` 로 바꾸고, 스레드 풀은 작업마다 문맥 복사 | `ThreadPoolExecutor.submit` 묶음(텍스트 추출·임베딩 파이프라인)과 답변 경로의 질의 임베딩 `run_in_executor` 에 문맥 복사. 하이브리드 검색 경로는 이미 복사함 |
| 프로세스 | – | 텍스트 추출·청킹 프로세스 풀, soffice → 부모에서 구간으로 |
| 결과 전달 | 같은 요청의 SSE 스트리밍 | 백그라운드 작업 뒤 Spring 콜백(httpx) → 추적 번호가 붙어 이어짐 |

### 브라우저(선택)

OpenTelemetry JS 의 fetch 계측을 넣으면 브라우저 요청부터 추적 번호가 이어집니다. 다른 출처(origin)의 웹 서버로 보낼 때는 `propagateTraceHeaderCorsUrls` 에 그 주소를 넣고, 웹 서버 CORS 에 `traceparent`·`tracestate` 헤더를 허용합니다. 예시는 `examples/demo-front/src/otel.js` 에 있습니다.

### 서비스 연결과 확인

1. Collector(4317·4318)는 웹 서버와 AI 서버가 모두 닿는 곳에 둡니다. 각 서비스의 `OTEL_EXPORTER_OTLP_ENDPOINT` 를 그 주소로 줍니다. 저장소의 `deploy/otelcol.yaml`·`deploy/jaeger.yaml` 은 127.0.0.1 에서만 받으므로, 다른 서버에서 보내거나 화면을 열려면 받는 주소를 그 서버가 닿는 주소로 바꿉니다.
2. 웹 서버 → AI 서버: agent 가 `traceparent` 헤더를 붙이고 AI 서버의 `setup_tracing` 이 이어받으므로 따로 할 일이 없습니다. 중간에 프록시·게이트웨이가 있으면 이 헤더를 지우지 않는지 확인합니다.
3. AI 서버 → ES: 클라이언트 버전에 따라 자동 계측 여부가 다릅니다. 「서비스별 적용」 표의 Elasticsearch 줄을 봅니다.
4. 확인: Jaeger(`http://<host>:16686`) 서비스 목록에 두 서비스 이름이 보이고, 채팅 한 건이 두 서비스의 구간을 함께 가진 하나의 추적으로 열리면 연결된 것입니다. Tracer 서비스 지도에는 웹 서버 → AI 서버 → Elasticsearch 선이 그려집니다.

### 도입 전에 정할 것

- **원문 저장.** 질문·답변·첨부 원문은 기본으로 남기지 않습니다(`TRACE_CONTENT_ENABLED`).
- **화면 접근.** analyzer 에는 로그인이 없습니다. `127.0.0.1` 밖으로 열 때는 앞에 사내 인증을 둡니다.
- **저장소와 보관.** `deploy/jaeger.yaml` 은 Jaeger 한 대에 디스크로 30일 보관합니다. 요청이 많으면 Jaeger 가 지원하는 Elasticsearch 같은 저장소로 바꿉니다.
- **서버 시간.** 서비스가 여러 서버에 나뉘면 서버 시간을 NTP 로 맞춥니다. 시간이 어긋나면 구간 순서와 지연 계산이 틀어집니다.
- **기록 비율.** 모든 요청을 기록합니다. 줄이려면 OpenTelemetry 샘플링 설정(`OTEL_TRACES_SAMPLER`)을 씁니다.

### 환경 변수

<details>
<summary><b>환경 변수</b></summary>

AI 서버(`reqtrace`)

| 변수 | 뜻 | 기본 |
|---|---|---|
| `OTEL_TRACING_ENABLED` | `true` 일 때만 추적 | 꺼짐 |
| `OTEL_EXPORTER_OTLP_ENDPOINT`, `OTEL_SERVICE_NAME` | OpenTelemetry 표준 변수. Collector 주소와 서비스 이름 | SDK 기본값 |
| `TRACE_CONTENT_ENABLED` | `true` 일 때만 입력·출력 원문 기록. 이미지는 `[image]` 표시만 | 꺼짐 |
| `TRACE_CONTENT_MAX_CHARS` | 원문을 실을 때 길이 상한 | `20000` |
| `TRACE_INFLIGHT_MARKERS` | `false` 면 진행 중 표시 구간을 보내지 않음 | 켜짐 |
| `TRACER_FAULTS_ENABLED` | `true` 일 때만 `X-Fault` 헤더의 원인 재현 스위치 동작 | 꺼짐 |

analyzer. `analyzer/scripts/run.sh` 는 `deploy/local.env` 가 있으면 먼저 읽습니다.

| 변수 | 뜻 | 기본 |
|---|---|---|
| `JAEGER_QUERY_URL` | 추적을 읽을 Jaeger 주소 | `http://127.0.0.1:16686` |
| `ANALYZER_PORT` | `run.sh` 가 띄우는 포트 | `8104` |
| `VLLM_METRICS_URL` | 모델 서버 `/metrics` 주소. 비우면 추적 안의 동시 호출 수로 추정 | 비어 있음 |
| `INTERNAL_LLM_PROVIDERS` | 사내 모델로 볼 제공자 이름. 나머지는 회사 밖 호출로 집계 | `vllm,local` |
| `WEB_SEARCH_TOOLS`, `URL_READ_TOOLS` | 웹 검색·웹 페이지 읽기로 볼 도구 이름 | 일반적인 도구 이름 목록 |
| `LOG_SOURCES` | `서비스이름=로그폴더` 를 쉼표로. 비우면 로그 기능 꺼짐 | 비어 있음 |
| `LOG_FILES_ALLOWED`, `LOG_FILES_DEFAULT` | 고를 수 있는 로그 파일과 기본 선택 | `info.log,warning.log,middleware.log` / `info.log,warning.log` |
| `TRACER_WEB_DIR` | 함께 내려 줄 화면 폴더 | `web/` |
| `DEPMAP_URL` | 패키지 의존성 탭이 요청을 넘길 depmap 주소 | `http://127.0.0.1:8110` |

depmap

| 변수 | 뜻 | 기본 |
|---|---|---|
| `DEPMAP_OSV_AUTO_HOURS` | 값을 주면 depmap 이 그 시간마다 OSV 자료를 받아 바꾸고 다시 읽음. 회사 밖으로 접속하므로 켤 때만 동작 | 꺼짐 |
| `DEPMAP_OSV_URL` | OSV 자료를 받을 주소. 사내 미러를 쓸 때 바꿈 | OSV 공식 PyPI `all.zip` |
| `DEPMAP_OSV_STALE_DAYS` | 가장 최근 공지가 이 일수보다 오래되면 화면에 경고 | `7` |

</details>

---

## 데이터 처리

- 질문·답변·첨부 원문은 기본으로 저장하지 않습니다. `TRACE_CONTENT_ENABLED=true` 일 때만 길이 상한을 두고 싣습니다.
- 민감 값은 저장 전(Collector)과 화면으로 내보내기 전(analyzer) 두 번 지우고, 개수만 남깁니다.
- 집계는 요청 단위로만 합니다. 사용자·계정 단위 집계는 만들지 않습니다.
- 스킬 점검은 요청 추적 기록과 잇지 않고, 사내 모델을 부르지 않습니다.
- 추적 기록은 Jaeger 에 30일 보관한 뒤 지웁니다(`deploy/jaeger.yaml`).
- depmap 은 대상 저장소를 읽기만 하고, 취약점은 받아 둔 OSV 자료로 대조해 대조 중에는 외부에 요청하지 않습니다. OSV 자료를 받을 때만 OSV 공개 저장소(또는 `DEPMAP_OSV_URL` 의 주소)에 접속하고, 패키지 목록은 보내지 않습니다. depmap 자체 화면의 묶음 계산(함께 올릴 버전 계산)은 uv 로 PyPI 에 접속합니다. Tracer 탭에서는 부르지 않습니다.

## 테스트

```bash
(cd analyzer && UV_PROJECT_ENVIRONMENT=$PWD/.venv uv run pytest -q)                # 분석 API 547개
(cd instrumentation/python && UV_PROJECT_ENVIRONMENT=$PWD/.venv uv run pytest -q)   # 계측 패키지 102개
(cd depmap && UV_PROJECT_ENVIRONMENT=$PWD/.venv uv run python -m pytest -q)          # depmap 56개(PyPI 접속 4개는 DEPMAP_NETWORK=1 일 때만)
examples/e2e_faults.sh                                                              # 서버를 모두 띄운 뒤 실행
```

`e2e_faults.sh` 는 원인 재현 스위치 9개(느린 모델, 저장 대기, 대기열, 큰 파일 파싱, 답 붙잡기, 답 되돌림, 도구 반복 실패, 느린 DB 쿼리, 첫 토큰 없음)마다 시연용 웹 서버를 거쳐 요청을 한 건씩 보내고, 분석 API 가 기대한 원인을 찾는지 확인합니다. 모델 서버 부하를 줄이려고 한 번에 한 건씩, 요청 사이에 간격을 둡니다.
