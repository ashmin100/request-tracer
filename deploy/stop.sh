#!/usr/bin/env bash
# start.sh 가 남긴 pid 파일의 프로세스만 끈다(이름으로 찾아 끄지 않는다).
# 사용: deploy/stop.sh [jaeger] [collector] [depmap] [spring] [front]   (인자 없으면 전부)
set -uo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
LOG="$ROOT/log"

# 컨테이너 1번 프로세스가 자식을 거두지 않아 끝난 프로세스가 좀비(Z)로 남는다. 좀비는 꺼진 것으로 본다.
alive() { # <pid>
  [ -r "/proc/$1/status" ] && ! grep -q '^State:[[:space:]]*Z' "/proc/$1/status"
}

targets=("$@")
[ ${#targets[@]} -eq 0 ] && targets=(front spring depmap collector jaeger)
for name in "${targets[@]}"; do
  pid_file="$LOG/$name.pid"
  if [ ! -f "$pid_file" ]; then
    echo "$name: pid 파일 없음"
    continue
  fi
  pid="$(cat "$pid_file")"
  if alive "$pid"; then
    kill "$pid"
    for _ in $(seq 1 20); do alive "$pid" || break; sleep 0.5; done
    if alive "$pid"; then
      echo "$name: 10초 안에 끝나지 않음 (pid $pid)" >&2
      continue
    fi
    echo "$name: 종료 (pid $pid)"
  else
    echo "$name: 이미 꺼져 있음 (pid $pid)"
  fi
  rm -f "$pid_file"
done
