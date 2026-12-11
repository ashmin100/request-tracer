#!/usr/bin/env bash
# 시연 프로세스를 nohup 으로 띄우고 pid 를 log/<이름>.pid 에 남긴다.
# 사용: deploy/start.sh [jaeger] [collector] [depmap] [spring] [front]   (인자 없으면 jaeger collector depmap)
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
TOOLS="$ROOT/.tools"
LOG="$ROOT/log"
mkdir -p "$LOG"

# 컨테이너 1번 프로세스가 자식을 거두지 않아 끝난 프로세스가 좀비(Z)로 남는다. 좀비는 꺼진 것으로 본다.
alive() { # <pid>
  [ -r "/proc/$1/status" ] && ! grep -q '^State:[[:space:]]*Z' "/proc/$1/status"
}

running() { # <이름>
  local pid_file="$LOG/$1.pid"
  [ -f "$pid_file" ] && alive "$(cat "$pid_file")"
}

launch() { # <이름> <명령...>
  local name="$1"; shift
  if running "$name"; then
    echo "$name: 이미 실행 중 (pid $(cat "$LOG/$name.pid"))"
    return
  fi
  nohup "$@" >"$LOG/$name.out" 2>&1 &
  echo $! >"$LOG/$name.pid"
  echo "$name: 시작 (pid $!, 로그 log/$name.out)"
}

start_jaeger() {
  # always_off: Jaeger 가 자기 조회 요청을 기록해 collector(4317)를 거쳐 자기 저장소에 쌓는 것을 막는다.
  launch jaeger env OTEL_TRACES_SAMPLER=always_off JAEGER_DATA="$LOG/jaeger-data" \
    "$TOOLS/jaeger-2.23.0/jaeger" --config "$ROOT/deploy/jaeger.yaml"
}

start_collector() {
  launch collector "$TOOLS/otelcol-0.166.0/otelcol-contrib" --config "$ROOT/deploy/otelcol.yaml"
}

# 패키지 의존성 탭이 읽는 depmap. 포트를 바꾸면 analyzer 에도 DEPMAP_URL 을 같은 주소로 준다.
start_depmap() {
  if [ ! -x "$ROOT/depmap/.venv/bin/python" ]; then
    echo "depmap: depmap/.venv 없음, 건너뜀 (만들기: cd depmap && source scripts/env.sh && uv sync)"
    return
  fi
  launch depmap "$ROOT/depmap/scripts/run.sh" "${DEPMAP_PORT:-8110}"
}

start_spring() {
  local jar="$ROOT/examples/demo-spring/build/libs/demo-spring.jar"
  if running spring; then
    echo "spring: 이미 실행 중 (pid $(cat "$LOG/spring.pid"))"
    return
  fi
  # 바뀐 소스가 있으면 다시 빌드한다(그대로면 Gradle 이 건너뛴다).
  # 공용 컨테이너라 우선순위를 낮추고, 데몬을 남기지 않고, 힙·작업자 수를 묶는다(examples/demo-spring/gradle.properties 와 같은 값).
  (cd "$ROOT/examples/demo-spring" && JAVA_HOME="$TOOLS/jdk-21" GRADLE_USER_HOME="$TOOLS/gradle-home" \
    nice -n 10 ./gradlew --no-daemon --quiet -Dorg.gradle.jvmargs=-Xmx768m -Dorg.gradle.workers.max=2 bootJar)
  # 공용 컨테이너라 우선순위를 낮추고 힙·스레드·CPU 수를 묶는다. 로그는 log/spring.log(10MB씩 최대 30MB)에 쓰고,
  # log/spring.out 에는 경고 이상과 agent 출력만 남긴다.
  OTEL_SERVICE_NAME="${OTEL_SERVICE_NAME:-demo-spring}" \
  OTEL_EXPORTER_OTLP_ENDPOINT="${OTEL_EXPORTER_OTLP_ENDPOINT:-http://127.0.0.1:4318}" \
  OTEL_EXPORTER_OTLP_PROTOCOL=http/protobuf \
  OTEL_METRICS_EXPORTER=none \
  OTEL_LOGS_EXPORTER=none \
  DEMO_FILES_DIR="$ROOT/examples/demo-files" \
  launch spring nice -n 10 "$TOOLS/jdk-21/bin/java" \
    -Xms128m -Xmx512m -XX:MaxMetaspaceSize=192m -XX:ReservedCodeCacheSize=96m -Xss512k \
    -XX:+UseSerialGC -XX:ActiveProcessorCount=2 -XX:+ExitOnOutOfMemoryError \
    -javaagent:"$TOOLS/opentelemetry-javaagent-2.34.0.jar" \
    -jar "$jar" --server.address=127.0.0.1 --server.port=8102 \
    --logging.file.name="$LOG/spring.log" --logging.threshold.console=WARN
}

start_front() {
  launch front "${PYTHON:-python3}" -m http.server 8103 --bind 127.0.0.1 --directory "$ROOT/examples/demo-front"
}

targets=("$@")
[ ${#targets[@]} -eq 0 ] && targets=(jaeger collector depmap)
for t in "${targets[@]}"; do
  case "$t" in
    jaeger|collector|depmap|spring|front) "start_$t" ;;
    *) echo "모르는 이름: $t (jaeger, collector, depmap, spring, front)" >&2; exit 1 ;;
  esac
done
