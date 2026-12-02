"""스킬 점검 API. 요청 추적 데이터와 연결하지 않는 독립 기능이다."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException, Request
from fastapi.concurrency import run_in_threadpool
from pydantic import BaseModel

from tracer.skills import fetch, recommend as rec
from tracer.skills.rules import Finding, scan, summarize

NOTES = [
    "패턴 검사라 문장을 바꿔 쓴 지시는 놓칠 수 있음",
    "파일을 실행하거나 설치하지 않고 내용만 읽었음",
    "결과가 없다고 안전하다는 뜻은 아님. 확인 없이 실행되는 항목부터 직접 읽어 보는 것을 권함",
]
AUTO_KINDS = {"auto_exec", "broad_permission"}


class SkillCheck(BaseModel):
    source: str
    files_scanned: int
    summary: dict[str, int]
    auto_exec: list[Finding]  # 확인 없이 실행되는 것
    findings: list[Finding]
    notes: list[str]


def build_router() -> APIRouter:
    r = APIRouter()

    @r.post("/api/skills/check", response_model=SkillCheck)
    async def check(request: Request) -> SkillCheck:
        ctype = request.headers.get("content-type", "")
        try:
            if ctype.startswith("multipart/form-data"):
                form = await request.form()
                upload = form.get("file")
                if upload is None or isinstance(upload, str):
                    raise HTTPException(400, "zip 파일을 file 항목으로 보내 주세요")
                data = await upload.read(fetch.MAX_BYTES + 1)
                files = await run_in_threadpool(fetch.from_zip, data)
                source = f"zip: {upload.filename or '업로드'}"
            else:
                try:
                    body: Any = await request.json()
                except ValueError:
                    body = None
                url = body.get("url") if isinstance(body, dict) else None
                if not isinstance(url, str) or not url.strip():
                    raise HTTPException(400, "GitHub 링크(url) 또는 zip 파일(file)을 보내 주세요")
                files, source = await fetch.from_github(url)
        except fetch.FetchError as e:
            raise HTTPException(e.status, e.message) from None
        found = await run_in_threadpool(scan, files)  # 파일 내용은 저장하지 않고 검사 뒤 버린다
        return SkillCheck(source=source, files_scanned=len(files), summary=summarize(found),
                          auto_exec=[f for f in found if f.kind in AUTO_KINDS], findings=found, notes=NOTES)

    @r.get("/api/skills/recommend")
    async def recommend(category: str | None = None, q: str | None = None) -> dict[str, Any]:
        snap = rec.load_snapshot()
        if snap is None:
            return {"collected_at": None, "sources": [], "categories": [], "items": [], "message": rec.EMPTY_MESSAGE}
        return rec.recommend(snap, category, q)

    return r
