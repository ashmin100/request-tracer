#!/usr/bin/env bash
# 시연용 Spring 을 실제 AI 서버 인증·ES 접속 정보와 함께 다시 띄운다.
# 비밀 값은 실행할 때마다 직접 입력한다. 파일·로그·화면에 남기지 않고 Spring 프로세스 환경에만 넘긴다.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"

read -rsp "AI 서버 로그인 토큰(브라우저 개발자 도구의 Authorization 값, 'Bearer ' 는 있어도 없어도 됨, 입력은 보이지 않음): " token; echo
[ -z "$token" ] && { echo "토큰이 비어 있어 중단한다." >&2; exit 1; }
case "$token" in Bearer\ *) ;; *) token="Bearer $token" ;; esac

read -rp "ES 주소(예: http://<호스트>:9200): " es_url
read -rp "ES 아이디(없으면 Enter): " es_user
read -rsp "ES 비밀번호(없으면 Enter, 입력은 보이지 않음): " es_pass; echo
read -rp "계정 번호 account_id(토큰의 사용자와 같게, 모르면 Enter): " account_id
read -rp "도메인 번호 domain_id(모르면 Enter): " domain_id
read -rp "모델 이름(AI 서버 요청의 model 값, 모르면 Enter): " model
read -rp "파일 서버 주소(AI 서버 요청의 file_server_url, 시연 파일만 쓰면 Enter): " file_url
read -rsp "파일 서버 토큰(AI 서버 요청의 file_server_token, 없으면 Enter, 입력은 보이지 않음): " file_token; echo
read -rp "실제 첨부 목록(file_id 또는 표시 이름=file_id 를 쉼표로, 예: 분기보고서.pptx=abc123,def456, 없으면 Enter): " real_files

"$ROOT/deploy/stop.sh" spring || true

AI_AUTHORIZATION="$token" \
ES_SERVER_URL="$es_url" ES_USER="$es_user" ES_PASSWORD="$es_pass" \
DEMO_ACCOUNT_ID="${account_id:-${DEMO_ACCOUNT_ID:-1}}" DEMO_DOMAIN_ID="${domain_id:-${DEMO_DOMAIN_ID:-1}}" \
AI_MODEL="${model:-${AI_MODEL:-}}" FILE_SERVER_URL="${file_url:-${FILE_SERVER_URL:-}}" \
FILE_SERVER_TOKEN="$file_token" DEMO_REAL_FILES="$real_files" \
  "$ROOT/deploy/start.sh" spring

unset token es_pass file_token
echo "spring 을 다시 띄웠다. 상태: curl -s -o /dev/null -w '%{http_code}\n' http://127.0.0.1:8102/api/demo-files"
