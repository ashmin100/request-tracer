"""패키지 의존성 탭: /api/deps/* 를 따로 도는 depmap 에 그대로 넘긴다.

depmap 은 보안 공지 묶음을 다시 읽는 무거운 계산을 하므로 Tracer 와 다른 프로세스로 돈다.
여기서는 기다리기만 하므로 다른 Tracer 요청을 늦추지 않는다. 이번 단계는 보기 전용이라 GET 만 넘긴다.
"""
from __future__ import annotations

import os

import httpx
from fastapi import APIRouter, HTTPException, Request, Response

TIMEOUT_S = 30


def build_router(base_url: str | None = None, transport: httpx.AsyncBaseTransport | None = None) -> APIRouter:
    base = (base_url or os.getenv("DEPMAP_URL", "http://127.0.0.1:8110")).rstrip("/")
    r = APIRouter()

    @r.get("/api/deps/{path:path}")
    async def forward(path: str, request: Request) -> Response:
        # %2F 가 풀린 뒤 . · .. 이 정리되면 depmap 의 /api 밖(문서·화면)으로 나간다. 풀린 ? · # 는 뒤를 잘라 .. 만 남기고,
        # 제어 문자는 URL 을 못 만든다. 패키지·프로젝트 이름에는 어느 것도 들어가지 않는다
        if any(seg in (".", "..") for seg in path.split("/")) or any(ch in "?#" or ord(ch) < 32 or ord(ch) == 127 for ch in path):
            raise HTTPException(404, {"status": "not_found"})
        try:
            async with httpx.AsyncClient(transport=transport, timeout=TIMEOUT_S) as c:
                res = await c.get(f"{base}/api/{path}", params=request.query_params)
        except httpx.TimeoutException:
            raise HTTPException(504, {"status": "depmap_timeout"}) from None
        except httpx.TransportError:
            raise HTTPException(503, {"status": "depmap_down"}) from None
        return Response(res.content, res.status_code, media_type=res.headers.get("content-type"))

    return r
