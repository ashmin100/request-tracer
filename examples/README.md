# 시연 환경

브라우저 화면(8103) → 시연 웹 서버(8102) → AI 서버(8101) → 사내 모델·ES·파일 서버로 실제 요청을 보내 추적을 모읍니다. 시연 웹 서버(`demo-spring`)는 실제 Spring 백엔드 자리에 들어가는 대역이고, 브라우저 화면(`demo-front`)은 채팅 화면 대역입니다. 실제 서비스에 붙이는 방법은 [README 「도입 방법」](../README.md#도입-방법)에 있습니다.

## ES 두 곳

| 설정 | 쓰는 곳 | 역할 |
|---|---|---|
| `ES_SERVER_URL`·`ES_USER` | 웹 서버가 채팅 요청에 실어 AI 서버로 넘김 | 실제 서비스 ES. AI 서버가 문서 검색 등에 쓴다 |
| `DEMO_ES_URL`·`DEMO_ES_USER` | 시연 웹 서버 | 채팅방·메시지·첨부·사용량 기록. `reqtrace-demo-` 로 시작하는 인덱스 5개를 만들어 여기에만 쓴다 |

두 주소가 같으면 웹 서버가 기동하지 않습니다. 시연 기록이 실제 서비스 ES 에 섞이지 않게 하는 장치입니다.

## 띄우는 순서

Collector·Jaeger·분석 화면은 [README 「빠른 시작」](../README.md#빠른-시작)대로 먼저 띄웁니다.

1. 시연 기록용 ES 를 띄웁니다. 한 대 안에서만 쓰는 단일 노드이고 인증을 끕니다. ES 는 root 로 실행되지 않으므로 전용 계정으로 띄우고, 설치 폴더는 그 계정이 읽을 수 있는 곳에 둡니다.
   ```bash
   D=/opt/reqtrace-demo-es; V=9.5.5
   mkdir -p $D/data $D/logs && cd $D
   curl -fLO https://artifacts.elastic.co/downloads/elasticsearch/elasticsearch-$V-linux-x86_64.tar.gz
   echo "$(curl -fsL https://artifacts.elastic.co/downloads/elasticsearch/elasticsearch-$V-linux-x86_64.tar.gz.sha512 | cut -d' ' -f1)  elasticsearch-$V-linux-x86_64.tar.gz" | sha512sum -c - && \
   tar -xzf elasticsearch-$V-linux-x86_64.tar.gz
   cat >> elasticsearch-$V/config/elasticsearch.yml <<EOF
   network.host: 127.0.0.1
   http.port: 9296
   transport.port: 9396
   discovery.type: single-node
   xpack.security.enabled: false
   path.data: $D/data
   path.logs: $D/logs
   EOF
   printf -- '-Xms1g\n-Xmx1g\n' > elasticsearch-$V/config/jvm.options.d/heap.options
   useradd -r -M -s /usr/sbin/nologin esdemo && chown -R esdemo: $D
   runuser -u esdemo -- $D/elasticsearch-$V/bin/elasticsearch -d -p $D/es.pid
   curl http://127.0.0.1:9296/        # 버전 정보가 나오면 된다. 끌 때: kill $(cat $D/es.pid)
   ```
2. AI 서버를 계측을 켠 채 8101 에 띄웁니다. 계측 연결은 [README 「AI 서버(Python)」](../README.md#ai-서버python)를 따릅니다.
   ```bash
   export OTEL_TRACING_ENABLED=true OTEL_SERVICE_NAME=aichatter
   export OTEL_EXPORTER_OTLP_ENDPOINT=http://127.0.0.1:4318
   export TRACE_CONTENT_ENABLED=true   # 개발 서버에서만. 모델 입력·출력 원문을 기록
   uvicorn main:app --host 127.0.0.1 --port 8101 --workers 1
   ```
3. `deploy/local.env.example` 을 `deploy/local.env` 로 복사해 연결 정보를 채웁니다. 실제 ES 주소·아이디, 파일 서버 주소, 계정·도메인 번호, `DEMO_ES_URL=http://127.0.0.1:9296` 입니다. AI 서버 주소가 8101 이 아니면 `AI_SERVER_URL` 을 더합니다.
4. 웹 서버와 브라우저 화면을 띄웁니다. 웹 서버는 비밀 값을 차례로 묻고 파일에 남기지 않습니다.
   ```bash
   deploy/start_spring_with_auth.sh
   deploy/start.sh front
   ```
   `deploy/local.env` 에 없는 연결 정보는 이 질문들 앞에 먼저 묻습니다.

   | 순서 | 질문 | 넣을 값 |
   |---|---|---|
   | 1 | AI 서버 로그인 토큰 | 실제 서비스 로그인 토큰 |
   | 2 | 실제 ES 비밀번호 | `ES_USER` 의 비밀번호. 인증을 켠 ES 에서 비우면 AI 서버가 ES 에 붙지 못한다 |
   | 3 | 시연 기록용 ES 비밀번호 | 인증을 끈 시연 ES 면 Enter |
   | 4 | 파일 서버 토큰 | 로그인 토큰과 같으면 Enter |
   | 5 | 웹 검색 API 키 | 없으면 Enter |
   | 6 | 실제 첨부 목록 | 없으면 Enter |
5. 확인합니다.
   ```bash
   curl -s -o /dev/null -w '%{http_code}\n' http://127.0.0.1:8102/api/demo-files   # 200
   curl -s 'http://127.0.0.1:9296/_cat/indices/reqtrace-demo-*?h=index'           # 5줄
   ```
   `http://127.0.0.1:8103/` 에서 채팅을 보내면 `http://127.0.0.1:8104/` 에 요청이 쌓입니다. 화면은 브라우저에서 8102 를 직접 부르므로, 원격 개발 환경이면 8102 포트도 연결해 둡니다.

새 채팅방이면 웹 서버와 AI 서버가 ES 에서 문서를 id 로 찾을 때 404(문서 없음)가 남습니다. 찾아보고 없으면 새로 만드는 정상 흐름입니다.
