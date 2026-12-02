#!/usr/bin/env bash
# analyzer(분석 API + web/ 화면)를 127.0.0.1:8104 에 띄운다. pid·로그는 저장소 루트 log/ 아래.
# 다시 띄우면 이전 프로세스를 먼저 끈다. 끄기만: scripts/run.sh stop
set -euo pipefail
HERE="$(cd "$(dirname "$0")/.." && pwd)"
LOG_DIR="$(cd "$HERE/.." && pwd)/log"
PID_FILE="$LOG_DIR/analyzer.pid"
mkdir -p "$LOG_DIR"

if [[ -f "$PID_FILE" ]] && kill -0 "$(cat "$PID_FILE")" 2>/dev/null; then
  kill "$(cat "$PID_FILE")"
  for _ in $(seq 20); do kill -0 "$(cat "$PID_FILE")" 2>/dev/null || break; sleep 0.2; done
fi
rm -f "$PID_FILE"
[[ "${1:-}" == "stop" ]] && exit 0

if [[ ! -x "$HERE/.venv/bin/python" ]]; then
  # 컨테이너 기본 UV_PROJECT_ENVIRONMENT 는 다른 서버의 venv 다. analyzer 전용 .venv 로 고정한다
  UV_PROJECT_ENVIRONMENT="$HERE/.venv" uv sync --project "$HERE" --python 3.11
fi

cd "$HERE"
export JAEGER_QUERY_URL="${JAEGER_QUERY_URL:-http://127.0.0.1:16686}"
nohup "$HERE/.venv/bin/python" -m uvicorn main:app --host 127.0.0.1 --port "${ANALYZER_PORT:-8104}" \
  >>"$LOG_DIR/analyzer.log" 2>&1 &
echo $! >"$PID_FILE"
echo "analyzer pid $(cat "$PID_FILE") → http://127.0.0.1:${ANALYZER_PORT:-8104} (로그 $LOG_DIR/analyzer.log)"
