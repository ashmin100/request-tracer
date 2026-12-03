"""스킬 파일 가져오기. GitHub 공개 저장소(API·raw 로 읽기만, 토큰 없이) 또는 zip 업로드.

저장하지 않고 메모리에서만 다룬다. 상한: 파일 500개, 합 10MB.
"""

from __future__ import annotations

import asyncio
import io
import re
import zipfile
from pathlib import PurePosixPath
from urllib.parse import quote, urlsplit

import httpx

MAX_FILES = 500
MAX_BYTES = 10 * 1024 * 1024
TEXT_EXT = {".md", ".markdown", ".txt", ".json", ".yaml", ".yml", ".toml", ".sh", ".bash", ".zsh", ".py", ".js",
            ".mjs", ".cjs", ".ts", ".tsx", ".jsx", ".ps1", ".rb", ".pl", ".lua", ".ini", ".cfg", ".bat", ".cmd"}
TEXT_NAMES = {"Makefile", "Dockerfile", ".mcp.json"}
_NAME = re.compile(r"^[A-Za-z0-9_.-]+$")


class FetchError(Exception):
    def __init__(self, status: int, message: str) -> None:
        super().__init__(message)
        self.status = status
        self.message = message


def is_text_path(path: str) -> bool:
    """검사할 파일인지. 확장자 없는 파일은 #! 로 시작하는 스크립트일 수 있어 받는다."""
    p = PurePosixPath(path)
    return p.suffix.lower() in TEXT_EXT or p.name in TEXT_NAMES or not p.suffix


def parse_github_url(url: str) -> tuple[str, str, str | None, str]:
    """(owner, repo, ref, 경로). github.com 의 https 주소만 받는다(다른 곳으로 요청이 가지 않게)."""
    bad = FetchError(400, "GitHub 공개 저장소 주소(https://github.com/소유자/저장소[/tree/브랜치/경로])만 받을 수 있습니다")
    try:
        u = urlsplit(url.strip())
    except ValueError:
        raise bad from None
    if u.scheme != "https" or u.hostname not in ("github.com", "www.github.com") or u.username or u.password \
            or u.port not in (None, 443):
        raise bad
    parts = [p for p in u.path.split("/") if p]
    if len(parts) < 2 or any(p in (".", "..") for p in parts):
        raise bad
    owner, repo = parts[0], parts[1].removesuffix(".git")
    if not _NAME.match(owner) or not _NAME.match(repo):
        raise bad
    if len(parts) == 2:
        return owner, repo, None, ""
    if parts[2] not in ("tree", "blob") or len(parts) < 4:
        raise bad
    return owner, repo, parts[3], "/".join(parts[4:])


def _check_limits(count: int, total: int) -> None:
    if count > MAX_FILES:
        raise FetchError(413, f"파일이 {MAX_FILES}개를 넘습니다. 스킬 폴더 하나의 링크로 다시 보내 주세요")
    if total > MAX_BYTES:
        raise FetchError(413, "파일 크기 합이 10MB 를 넘습니다. 스킬 폴더 하나의 링크로 다시 보내 주세요")


async def from_github(url: str, transport: httpx.AsyncBaseTransport | None = None,
                      not_read: list[str] | None = None) -> tuple[dict[str, bytes], str]:
    """not_read 를 주면 검사하지 않는 형식이라 받지 않은 파일 이름을 거기에 더한다."""
    owner, repo, ref, path = parse_github_url(url)
    headers = {"Accept": "application/vnd.github+json", "User-Agent": "request-tracer-skill-check"}
    async with httpx.AsyncClient(timeout=15.0, transport=transport, headers=headers, follow_redirects=False) as c:
        try:
            if ref is None:
                r = await c.get(f"https://api.github.com/repos/{owner}/{repo}")
                _raise_for(r, "저장소가 없거나 비공개입니다(공개 저장소만 읽을 수 있습니다)")
                ref = str(r.json().get("default_branch") or "main")
            r = await c.get(f"https://api.github.com/repos/{owner}/{repo}/git/trees/{quote(ref, safe='')}",
                            params={"recursive": "1"})
            _raise_for(r, "브랜치를 찾을 수 없거나 비공개 저장소입니다")
            body = r.json()
        except httpx.HTTPError:
            raise FetchError(502, "GitHub 에 연결하지 못했습니다. 잠시 뒤 다시 시도해 주세요") from None
        if body.get("truncated"):
            raise FetchError(413, "저장소 파일이 너무 많아 목록이 잘렸습니다. 스킬 폴더 하나의 링크로 다시 보내 주세요")
        under = [b for b in body.get("tree") or [] if b.get("type") == "blob"
                 and (not path or b["path"] == path or b["path"].startswith(path.rstrip("/") + "/"))]
        blobs = [b for b in under if is_text_path(b["path"])]
        if not_read is not None:
            not_read += [b["path"] for b in under if not is_text_path(b["path"])]
        if not blobs:
            raise FetchError(404, "그 경로에서 읽을 파일을 찾지 못했습니다")
        _check_limits(len(blobs), sum(int(b.get("size") or 0) for b in blobs))
        sem = asyncio.Semaphore(8)

        async def one(p: str) -> tuple[str, bytes]:
            async with sem:
                raw = await c.get(f"https://raw.githubusercontent.com/{owner}/{repo}/{quote(ref)}/{quote(p)}")
                raw.raise_for_status()
                return p, raw.content

        try:
            files = dict(await asyncio.gather(*(one(b["path"]) for b in blobs)))
        except httpx.HTTPError:
            raise FetchError(502, "GitHub 에서 파일을 읽지 못했습니다. 잠시 뒤 다시 시도해 주세요") from None
    _check_limits(len(files), sum(len(v) for v in files.values()))
    return files, f"github.com/{owner}/{repo}@{ref}" + (f"/{path}" if path else "")


def _raise_for(r: httpx.Response, not_found: str) -> None:
    if r.status_code == 404:
        raise FetchError(404, not_found)
    if r.status_code in (403, 429):
        raise FetchError(429, "GitHub 조회 한도에 걸렸습니다. 잠시 뒤 다시 시도해 주세요")
    if r.status_code >= 400:
        raise FetchError(502, f"GitHub 응답 오류({r.status_code})")


def from_zip(data: bytes, not_read: list[str] | None = None) -> dict[str, bytes]:
    """not_read 를 주면 검사하지 않는 형식이라 읽지 않은 파일 이름을 거기에 더한다."""
    if len(data) > MAX_BYTES:
        raise FetchError(413, "zip 파일이 10MB 를 넘습니다")
    try:
        z = zipfile.ZipFile(io.BytesIO(data))
    except zipfile.BadZipFile:
        raise FetchError(422, "zip 파일이 아니거나 깨졌습니다") from None
    with z:
        infos = [i for i in z.infolist() if not i.is_dir()]
        for i in infos:
            name = i.filename.replace("\\", "/")
            if name.startswith("/") or ":" in name or ".." in name.split("/"):
                raise FetchError(422, "zip 안에 경로 조작이 의심되는 파일 이름이 있어 열지 않았습니다")
        _check_limits(len(infos), sum(i.file_size for i in infos))
        files: dict[str, bytes] = {}
        total = 0
        for i in infos:
            if not is_text_path(i.filename):
                if not_read is not None:
                    not_read.append(i.filename)
                continue
            buf = bytearray()
            with z.open(i) as fh:  # 머리글의 크기를 믿지 않고 실제로 풀리는 양을 센다(압축 폭탄 방지)
                while chunk := fh.read(64 * 1024):
                    buf += chunk
                    total += len(chunk)
                    if total > MAX_BYTES:
                        raise FetchError(413, "압축을 풀면 10MB 를 넘습니다")
            files[i.filename] = bytes(buf)
    return files
