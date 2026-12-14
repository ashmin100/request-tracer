#!/usr/bin/env python3
"""Jaeger 에서 떠 둔 기록(OTLP JSON)을 Jaeger 에 다시 넣는다.

백업 파일은 서비스별로 `/api/v3/traces` 응답을 저장한 것이라 같은 요청이 여러 파일에 겹쳐 있다.
(traceId, spanId) 가 같은 구간은 한 번만 보낸다. 기록 시각은 바꾸지 않는다.
Jaeger 에서 받은 백업만 넣는다. Collector 의 민감 값 지우기를 거치지 않기 때문이다.

    python scripts/import_jaeger_backup.py <백업.json>... [--endpoint http://127.0.0.1:14318/v1/traces]
"""
import argparse
import json
import sys
import urllib.error
import urllib.request


def merge_resource_spans(payloads):
    """여러 백업의 resourceSpans 를 순서대로 합치고, 앞에서 나온 구간은 뺀다."""
    seen, out = set(), []
    for payload in payloads:
        for rs in payload["result"]["resourceSpans"]:
            scopes = []
            for ss in rs["scopeSpans"]:
                spans = []
                for s in ss["spans"]:
                    key = (s["traceId"], s["spanId"])
                    if key not in seen:
                        seen.add(key)
                        spans.append(s)
                if spans:
                    scopes.append({**ss, "spans": spans})
            if scopes:
                out.append({**rs, "scopeSpans": scopes})
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("files", nargs="+")
    ap.add_argument("--endpoint", default="http://127.0.0.1:14318/v1/traces")
    args = ap.parse_args()
    payloads = []
    for f in args.files:
        with open(f, encoding="utf-8") as fp:
            payloads.append(json.load(fp))
    merged = merge_resource_spans(payloads)
    traces, spans = set(), 0
    for i, rs in enumerate(merged):
        body = json.dumps({"resourceSpans": [rs]}).encode()
        req = urllib.request.Request(args.endpoint, data=body, headers={"Content-Type": "application/json"})
        try:
            urllib.request.urlopen(req, timeout=30).close()
        except urllib.error.URLError as e:
            sys.exit(f"전송 실패({i}/{len(merged)} 묶음까지 보냄): {e}")
        for ss in rs["scopeSpans"]:
            spans += len(ss["spans"])
            traces.update(s["traceId"] for s in ss["spans"])
    print(f"요청 {len(traces)}건, 구간 {spans}개를 보냈다.")


if __name__ == "__main__":
    main()
