#!/usr/bin/env bash
# Collector(4318)로 시험 span 1개를 보내고, Jaeger 조회 API 에서 가려진 결과를 출력한다.
# 속성·이벤트·상태 메시지에 가짜 민감 값을 넣어 가리기 규칙을 확인한다.
set -euo pipefail
COLLECTOR="${OTEL_EXPORTER_OTLP_ENDPOINT:-http://127.0.0.1:4318}"
JAEGER="${JAEGER_QUERY_URL:-http://127.0.0.1:16686}"

trace_id="$(od -An -N16 -tx1 /dev/urandom | tr -d ' \n')"
span_id="$(od -An -N8 -tx1 /dev/urandom | tr -d ' \n')"
now_ns="$(date +%s%N)"

curl -fsS -X POST "$COLLECTOR/v1/traces" -H 'Content-Type: application/json' -d @- <<JSON
{"resourceSpans":[{"resource":{"attributes":[{"key":"service.name","value":{"stringValue":"tracer-selftest"}}]},
 "scopeSpans":[{"spans":[{"traceId":"$trace_id","spanId":"$span_id","name":"selftest","kind":1,
  "startTimeUnixNano":"$now_ns","endTimeUnixNano":"$((now_ns + 5000000))",
  "attributes":[
   {"key":"app.prompt.preview","value":{"stringValue":"원문 앞부분"}},
   {"key":"user.note","value":{"stringValue":"연락처 hong@example.com, 010-1234-5678"}},
   {"key":"app.rrn","value":{"stringValue":"900101-1234567"}},
   {"key":"http.url","value":{"stringValue":"http://x/api?api_key=abcd1234efgh"}},
   {"key":"app.trace_like","value":{"stringValue":"1733112345678901 context length 140213 > 131072"}},
   {"key":"gen_ai.usage.input_tokens","value":{"intValue":"42"}}],
  "events":[{"timeUnixNano":"$now_ns","name":"exception",
   "attributes":[{"key":"exception.message","value":{"stringValue":"auth failed for sk-ABCDEFGHIJKLMNOPQRSTUV"}}]}],
  "status":{"code":2,"message":"메일 kim@example.org 로 전송 실패"}}]}]}]}
JSON
echo
echo "trace_id=$trace_id"
for _ in $(seq 1 20); do
  body="$(curl -fsS "$JAEGER/api/v3/traces/$trace_id" 2>/dev/null || true)"
  if [ -n "$body" ] && echo "$body" | grep -q selftest; then
    echo "$body"
    exit 0
  fi
  sleep 0.5
done
echo "Jaeger 에서 찾지 못함" >&2
exit 1
