"""요청 로그 붙여 보기. 로그를 따로 저장하지 않고, 있는 로그 파일을 그때그때 끝에서부터 줄 단위로 읽는다.

설정(환경 변수):
- LOG_SOURCES: `서비스이름=로그폴더` 를 쉼표로. 비어 있으면 기능 꺼짐
- LOG_FILES_ALLOWED: 고를 수 있는 파일 이름(기본 info.log,warning.log,middleware.log)
- LOG_FILES_DEFAULT: 기본 선택(기본 info.log,warning.log)
archive=1 이면 `<로그폴더>/archive/<YYYY-MM-DD>/` 중 추적 시작 날짜 ±1일 폴더도 찾는다.
"""

from __future__ import annotations

import os
import re
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Iterator

from pydantic import BaseModel

MAX_LINES = 500
MAX_LINE_CHARS = 500
MAX_BYTES_PER_FILE = 64 * 1024 * 1024  # 파일당 읽는 상한(끝에서부터). 넘으면 truncated
BLOCK_BYTES = 64 * 1024
STOP_BEFORE_US = 5 * 60 * 1_000_000  # 추적 시작 5분 전보다 이른 줄 구간에 들어서면 그만 읽는다

_ANSI = re.compile(r"\x1b\[[0-9;?]*[A-Za-z]")
_TS = re.compile(
    r"^\[?(\d{4}-\d{2}-\d{2})[ T](\d{2}:\d{2}:\d{2})(?:[.,](\d{1,6}))?\s*(Z|[+-]\d{2}:?\d{2})?\]?"
)
_LEVEL = re.compile(r"(?<![A-Za-z])(DEBUG|INFO|WARNING|WARN|ERROR|CRITICAL|FATAL)(?![A-Za-z])", re.I)
_REDACT = [
    re.compile(r"[\w.!#$%&'*+/=?^`{|}~-]+@[\w-]+(?:\.[\w-]+)+"),  # 이메일
    re.compile(r"(?:\+82[ .-]?|\b0)1[016789][ .-]?\d{3,4}[ .-]?\d{4}\b"),  # 휴대전화
    re.compile(r"\b\d{2}(?:0[1-9]|1[0-2])(?:0[1-9]|[12]\d|3[01])-[1-4]\d{6}\b"),  # 주민등록번호
    re.compile(r"\beyJ[\w-]+\.[\w-]+\.[\w-]+"),  # JWT
    re.compile(r"(?i)\bbearer\s+[\w.~+/=-]{8,}"),
    re.compile(r"(?i)\b(?:sk|pk|rk|tvly|ghp|gho|ghs|glpat|xox[abpr])[-_][A-Za-z0-9_-]{16,}"
               r"|\bAKIA[0-9A-Z]{16}\b|\bAIza[0-9A-Za-z_-]{35}"),  # API 키 모양
    re.compile(r"(?i)\"(?:password|passwd|secret|token|api[_-]?key|access_token|authorization)\"\s*:\s*\"[^\"]*\""),
    re.compile(r"(?i)\b(?:password|passwd|secret|token|api[_-]?key|access_token)\s*[=:]\s*[^\s,;&\"']+"),
]


class LogLine(BaseModel):
    ts_us: int | None
    level: str | None
    file: str
    service: str
    text: str


class TraceLogs(BaseModel):
    enabled: bool
    request_ids: list[str]
    lines: list[LogLine]
    truncated: bool
    searched_files: list[str]


class LogService(BaseModel):
    service: str
    files_allowed: list[str]
    files_default: list[str]
    archive_available: bool


class LogSources(BaseModel):
    enabled: bool
    services: list[LogService]


def _csv(name: str, default: str) -> list[str]:
    return [x.strip() for x in os.getenv(name, default).split(",") if x.strip()]


def sources() -> dict[str, Path]:
    out = {}
    for item in _csv("LOG_SOURCES", ""):
        svc, _, folder = item.partition("=")
        if svc.strip() and folder.strip():
            out[svc.strip()] = Path(folder.strip())
    return out


def files_allowed() -> list[str]:
    return _csv("LOG_FILES_ALLOWED", "info.log,warning.log,middleware.log")


def files_default() -> list[str]:
    return [f for f in _csv("LOG_FILES_DEFAULT", "info.log,warning.log") if f in files_allowed()]


def list_sources() -> LogSources:
    src = sources()
    return LogSources(enabled=bool(src), services=[
        LogService(service=s, files_allowed=files_allowed(), files_default=files_default(),
                   archive_available=(d / "archive").is_dir())
        for s, d in src.items()
    ])


def check_files(files: list[str]) -> str | None:
    """허용 목록 밖이거나 경로 조각이 섞인 이름이면 오류 문구."""
    allowed = set(files_allowed())
    for f in files:
        if "/" in f or "\\" in f or ".." in f or f not in allowed:
            return f"files 는 {sorted(allowed)} 중에서 고른다"
    return None


def redact_line(text: str) -> str:
    for p in _REDACT:
        text = p.sub("[REDACTED]", text)
    return text


def parse_line(text: str) -> tuple[int | None, str | None]:
    """줄 앞부분의 시각·레벨. 시간대 표기가 없으면 서버 지역 시각으로 본다."""
    ts = None
    m = _TS.match(text)
    if m:
        frac = (m.group(3) or "").ljust(6, "0")
        tz = m.group(4) or ""
        if tz == "Z":
            tz = "+00:00"
        elif tz and ":" not in tz:
            tz = f"{tz[:3]}:{tz[3:]}"
        try:
            ts = int(datetime.fromisoformat(f"{m.group(1)}T{m.group(2)}.{frac}{tz}").timestamp() * 1e6)
        except ValueError:
            ts = None
    lv = _LEVEL.search(text[:120])
    level = lv.group(1).upper() if lv else None
    return ts, "WARNING" if level == "WARN" else level


def _reverse_lines(path: Path, cap: int) -> Iterator[bytes | None]:
    """파일 끝에서부터 한 줄씩(바이트). 상한에 닿아 덜 읽었으면 마지막에 None."""
    with path.open("rb") as fh:
        fh.seek(0, os.SEEK_END)
        pos = fh.tell()
        read = 0
        rest = b""
        while pos > 0:
            if read >= cap:
                yield None
                return
            n = min(BLOCK_BYTES, pos, cap - read)
            pos -= n
            fh.seek(pos)
            rest = fh.read(n) + rest
            read += n
            parts = rest.split(b"\n")
            rest = parts[0]  # 앞쪽은 아직 줄 시작을 못 봤을 수 있다
            for line in reversed(parts[1:]):
                if line:
                    yield line
        if rest:
            yield rest


def _candidates(folder: Path, files: list[str], day: date | None, archive: bool) -> list[tuple[str, Path]]:
    out = [(f, folder / f) for f in files]
    if archive and day is not None:
        for d in (day - timedelta(days=1), day, day + timedelta(days=1)):
            sub = folder / "archive" / d.isoformat()
            out += [(f"archive/{d.isoformat()}/{f}", sub / f) for f in files]
    return [(rel, p) for rel, p in out if p.is_file()]


def search(service_ids: dict[str, list[str]], start_us: int | None, files: list[str], archive: bool) -> TraceLogs:
    """service_ids: 서비스 → 그 서비스 span 의 요청 번호들."""
    src = sources()
    request_ids = sorted({r for ids in service_ids.values() for r in ids})
    if not src or not request_ids:
        return TraceLogs(enabled=bool(src), request_ids=request_ids, lines=[], truncated=False, searched_files=[])
    day = datetime.fromtimestamp(start_us / 1e6).date() if start_us else None
    stop_us = start_us - STOP_BEFORE_US if start_us else None
    lines: list[LogLine] = []
    searched: list[str] = []
    truncated = False
    for svc, ids in service_ids.items():
        folder = src.get(svc)
        if folder is None or not ids:
            continue
        for rel, path in _candidates(folder, files, day, archive):
            searched.append(f"{svc}:{rel}")
            # 최근 줄이 파일 끝에 있으므로 끝에서부터 블록 단위로 거꾸로 읽는다
            found: list[LogLine] = []
            for chunk in _reverse_lines(path, MAX_BYTES_PER_FILE):
                if chunk is None:
                    truncated = True
                    break
                raw = chunk.decode("utf-8", errors="replace")
                matched = any(r in raw for r in ids)
                text = _ANSI.sub("", raw.rstrip("\r"))
                ts, level = parse_line(text)
                if stop_us is not None and ts is not None and ts < stop_us:
                    break  # 이 요청보다 한참 앞 구간
                if matched:
                    found.append(LogLine(ts_us=ts, level=level, file=rel, service=svc,
                                         text=redact_line(text)[:MAX_LINE_CHARS]))
            lines.extend(reversed(found))  # 파일 안 순서로 되돌린다
    # 시간순. 시각이 없는 줄은 뒤로(같은 파일 안 순서는 유지)
    lines.sort(key=lambda x: (x.ts_us is None, x.ts_us or 0))
    if len(lines) > MAX_LINES:
        lines, truncated = lines[:MAX_LINES], True
    return TraceLogs(enabled=True, request_ids=request_ids, lines=lines, truncated=truncated, searched_files=searched)
