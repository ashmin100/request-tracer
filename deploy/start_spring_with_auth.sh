#!/usr/bin/env bash
# 시연용 Spring 을 실제 AI 서버 인증·ES 접속 정보와 함께 다시 띄운다.
# 비밀이 아닌 연결 정보는 deploy/local.env(git 제외)에서 읽고, 비밀 값만 실행할 때마다 직접 입력한다.
# 비밀 값은 파일·로그·화면에 남기지 않고 Spring 프로세스 환경에만 넘긴다.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"

if [ -f "$ROOT/deploy/local.env" ]; then
  set -a; . "$ROOT/deploy/local.env"; set +a
  echo "연결 정보: deploy/local.env 에서 읽음"
else
  echo "deploy/local.env 가 없어 연결 정보를 묻는다(deploy/local.env.example 참고)."
fi

ask() { # <변수 이름> <질문>  이미 값이 있으면 묻지 않는다
  local name="$1" prompt="$2" value
  if [ -z "${!name:-}" ]; then
    read -rp "$prompt: " value
    printf -v "$name" '%s' "$value"
  fi
}
ask ES_SERVER_URL "ES 주소"
ask ES_USER "ES 아이디(없으면 Enter)"
ask FILE_SERVER_URL "파일 서버 주소(AI 서버 요청의 file_server_url)"
ask DEMO_ACCOUNT_ID "계정 번호 account_id"
ask DEMO_DOMAIN_ID "도메인 번호 domain_id"
# 시연 Spring 이 채팅방·메시지·첨부·사용 기록을 쓰는 ES. AI 서버로 넘기는 위 ES 와 따로 둔다.
ask DEMO_ES_URL "시연 기록용 ES 주소(예: http://127.0.0.1:9296)"
[ -z "$DEMO_ES_URL" ] && { echo "시연 기록용 ES 주소가 없어 중단한다(examples/README.md 참고)." >&2; exit 1; }
ask DEMO_ES_USER "시연 기록용 ES 아이디(인증을 끈 ES 면 Enter)"

read -rsp "AI 서버 로그인 토큰(Authorization 값, 'Bearer ' 는 있어도 없어도 됨, 입력은 보이지 않음): " token; echo
[ -z "$token" ] && { echo "토큰이 비어 있어 중단한다." >&2; exit 1; }

case "$token" in Bearer\ *) ;; *) token="Bearer $token" ;; esac
read -rsp "실제 ES 비밀번호(ES_USER 의 비밀번호, AI 서버가 검색에 씀, 입력은 보이지 않음): " es_pass; echo
read -rsp "시연 기록용 ES 비밀번호(인증을 끈 ES 면 Enter, 입력은 보이지 않음): " demo_es_pass; echo
# 비워 두면 보내지 않는다. 그러면 AI 서버가 받은 Authorization 헤더(Bearer 포함)를 파일 서버에도 그대로 쓴다.
read -rsp "파일 서버 토큰(로그인 토큰과 같으면 Enter, 입력은 보이지 않음): " file_token; echo
read -rsp "웹 검색 API 키(없으면 Enter, 입력은 보이지 않음): " search_key; echo
if [ -z "${DEMO_REAL_FILES:-}" ]; then
  read -rp "실제 첨부 목록(file_id 또는 표시 이름=file_id 를 쉼표로, 없으면 Enter): " DEMO_REAL_FILES
fi

"$ROOT/deploy/stop.sh" spring || true

# local.env 의 다른 값(DEMO_DOCSBOT_IDS, DEMO_WEB_SEARCH_ENGINE 등)은 위 set -a 로 이미 환경 변수라 그대로 넘어간다.
AI_AUTHORIZATION="$token" ES_PASSWORD="$es_pass" FILE_SERVER_TOKEN="$file_token" SEARCH_API_KEY="$search_key" \
ES_SERVER_URL="$ES_SERVER_URL" ES_USER="$ES_USER" FILE_SERVER_URL="$FILE_SERVER_URL" \
DEMO_ACCOUNT_ID="$DEMO_ACCOUNT_ID" DEMO_DOMAIN_ID="$DEMO_DOMAIN_ID" \
DEMO_ES_URL="$DEMO_ES_URL" DEMO_ES_USER="$DEMO_ES_USER" DEMO_ES_PASSWORD="$demo_es_pass" \
DEMO_ES_INSECURE="${DEMO_ES_INSECURE:-true}" \
AI_MODEL="${AI_MODEL:-}" DEMO_REAL_FILES="${DEMO_REAL_FILES:-}" \
DEMO_SKILLS="${DEMO_SKILLS:-}" DEMO_BLOCK_WORDS="${DEMO_BLOCK_WORDS:-}" DEMO_PRECHECK_BLOCK="${DEMO_PRECHECK_BLOCK:-}" \
  "$ROOT/deploy/start.sh" spring

unset token es_pass demo_es_pass file_token search_key
echo "spring 을 다시 띄웠다. 상태: curl -s -o /dev/null -w '%{http_code}\n' http://127.0.0.1:8102/api/demo-files"
