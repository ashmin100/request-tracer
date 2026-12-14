#!/usr/bin/env bash
# 로컬 화면 서버. 127.0.0.1 에만 연다. 포트는 첫 인자(기본 8110).
set -euo pipefail
source "$(dirname "${BASH_SOURCE[0]}")/env.sh"
cd "$ROOT"
exec nice -n 10 "$ROOT/.venv/bin/python" -m uvicorn --factory depmap.app:create_app --host 127.0.0.1 --port "${1:-8110}"
