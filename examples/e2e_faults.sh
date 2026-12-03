#!/usr/bin/env bash
# 원인 재현 스위치마다 시연 Spring 으로 요청을 한 건씩 보내고, 분석 API 가 기대한 원인을 찾는지 확인한다.
# 모델 서버 부하를 줄이려고 한 번에 한 건, 요청 사이에 GAP 초를 둔다.
# 사용: examples/e2e_faults.sh [스위치...]   (인자 없으면 전부)
#   ATTACH=<첨부 이름>  : 도구 안 LLM·저장 대기 시나리오에 쓸 첨부(시연 Spring 의 /api/demo-files 목록 중 하나)
#   TABLE_ATTACH=<이름> : 표 분석 실패 시나리오용 표 파일
set -uo pipefail
SPRING="${SPRING_URL:-http://127.0.0.1:8102}"
ANALYZER="${ANALYZER_URL:-http://127.0.0.1:8104}"
GAP="${GAP:-20}"
OUT="${OUT:-log/e2e}"
mkdir -p "$OUT"

ATTACH="${ATTACH:-$(curl -s "$SPRING/api/demo-files" | python3 -c 'import json,sys;l=json.load(sys.stdin);print(l[0] if l else "")')}"
# 채팅 경로(/api/chat-agent/stream)는 로그인 토큰이 있어야 한다. 시연 로그인은 비밀번호 없이 시연 계정 토큰을 준다.
TOKEN="$(curl -s -X POST "$SPRING/api/demo/login" | python3 -c 'import json,sys;print(json.load(sys.stdin)["accessToken"])')"

# 스위치|기대 규칙|질문|첨부
CASES=(
  "none||첨부 파일을 세 줄로 요약해 주세요.|$ATTACH"
  "slow_llm|R1|첨부 파일의 핵심 내용을 다섯 문단으로 자세히 설명해 주세요.|$ATTACH"
  "usage_wait|R2|첨부 파일을 세 줄로 요약해 주세요.|$ATTACH"
  "queue|R3|첨부 파일을 세 줄로 요약해 주세요.|$ATTACH"
  "big_parse|R4|첨부 파일 원본을 열어 첫 부분 내용을 그대로 보여 주세요.|$ATTACH"
  "hold|R5|오늘 회의를 준비할 때 챙길 것을 세 가지로 알려 주세요.|"
  "guard_retry|R6|올해 매출이 얼마인지 숫자로 알려 주세요.|"
  "tool_fail|R8|표에서 합계를 계산해 주세요.|${TABLE_ATTACH:-$ATTACH}"
  "slow_db|C1|안녕하세요. 한 문장으로 답해 주세요.|"
  "no_first_token|R7|안녕하세요. 한 문장으로 답해 주세요.|"
)

want=("$@")
pass=0; fail=0
for c in "${CASES[@]}"; do
  IFS='|' read -r fault rule question attach <<<"$c"
  if [ ${#want[@]} -gt 0 ] && [[ ! " ${want[*]} " =~ " $fault " ]]; then continue; fi
  tid=$(python3 -c 'import secrets;print(secrets.token_hex(16))')
  sid=$(python3 -c 'import secrets;print(secrets.token_hex(8))')
  body=$(python3 -c 'import json,sys;print(json.dumps({"messageData":sys.argv[1],"fileIds":[sys.argv[2]] if sys.argv[2] else []}))' "$question" "$attach")
  hdr=(-H 'Content-Type: application/json' -H "Authorization: Bearer $TOKEN" -H "traceparent: 00-$tid-$sid-01")
  [ "$fault" != none ] && hdr+=(-H "X-Fault: $fault")
  start=$(date +%s)
  code=$(curl -sN -m 300 -X POST "$SPRING/api/chat-agent/stream" "${hdr[@]}" -d "$body" -o "$OUT/$fault.sse" -w '%{http_code}')
  took=$(( $(date +%s) - start ))
  sleep 8   # Collector 묶음 전송·Jaeger 저장 대기
  got=$(curl -s "$ANALYZER/api/traces/$tid/causes" | python3 -c 'import json,sys
try: print(" ".join(sorted({c["rule_id"] for c in json.load(sys.stdin)})))
except Exception: print("(조회 실패)")')
  if [ -z "$rule" ] || [[ " $got " =~ " $rule " ]]; then verdict=통과; pass=$((pass+1)); else verdict=실패; fail=$((fail+1)); fi
  printf '%-15s http=%s %4ss  기대=%-4s 찾은 원인=[%s]  %s  trace=%s\n' "$fault" "$code" "$took" "${rule:--}" "$got" "$verdict" "$tid" | tee -a "$OUT/result.txt"
  sleep "$GAP"
done
echo "통과 $pass, 실패 $fail" | tee -a "$OUT/result.txt"
