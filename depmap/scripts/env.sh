# depmap 전용 환경. 컨테이너 전역 UV_PROJECT_ENVIRONMENT(/opt/venv)를 덮어써서
# AI 서버 개발 환경과 공용 uv 캐시를 건드리지 않게 한다. 모든 uv 명령 전에 source 한다.
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
export UV_PROJECT_ENVIRONMENT="$ROOT/.venv"
export UV_CACHE_DIR="$ROOT/.cache/uv"
