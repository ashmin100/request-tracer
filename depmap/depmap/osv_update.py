"""OSV PyPI 덤프(all.zip)를 바꿔 넣는다.

바뀌었을 때만 받고(ETag), 받은 파일은 MD5 와 실제로 읽히는지를 확인한 뒤에만 기존 파일과 바꾼다.
실패하면 기존 파일을 그대로 두고 이유를 메타 파일에 남긴다. 화면의 「받기 실패」 경고가 이 값을 읽는다.

    python -m depmap.osv_update               # 공식 저장소(또는 DEPMAP_OSV_URL)에서 받기
    python -m depmap.osv_update --from FILE   # 폐쇄망: 밖에서 받아 온 all.zip 들이기
"""
import argparse
import base64
import hashlib
import json
import os
import shutil
import sys
import tempfile
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

from depmap.osv import load_advisories

URL = os.environ.get("DEPMAP_OSV_URL", "https://storage.googleapis.com/osv-vulnerabilities/PyPI/all.zip")


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _meta_path(dest: Path) -> Path:
    return dest.with_name(dest.name + ".meta.json")


def read_meta(dest: Path) -> dict:
    try:
        return json.loads(_meta_path(dest).read_text())
    except (FileNotFoundError, ValueError):
        return {}


def _write_meta(dest: Path, meta: dict) -> None:
    fd, tmp = tempfile.mkstemp(prefix=".meta.", dir=dest.parent)
    try:
        with os.fdopen(fd, "w") as f:
            json.dump(meta, f, ensure_ascii=False, indent=1)
        os.chmod(tmp, 0o644)
        os.replace(tmp, _meta_path(dest))
    finally:
        Path(tmp).unlink(missing_ok=True)


def _download(url: str, etag: str | None, out, timeout: float) -> dict | None:
    """받은 내용을 out 에 쓰고 응답 정보를 돌려준다. 바뀌지 않았으면(304) None."""
    req = urllib.request.Request(url, headers={"User-Agent": "depmap-osv-update"})
    if etag:
        req.add_header("If-None-Match", etag)
    try:
        res = urllib.request.urlopen(req, timeout=timeout)
    except urllib.error.HTTPError as e:
        if e.code == 304:
            return None
        raise
    with res:
        md5 = hashlib.md5()
        while chunk := res.read(1 << 20):
            md5.update(chunk)
            out.write(chunk)
        # GCS 는 x-goog-hash 에 MD5 를 준다. 미러가 주지 않으면 확인을 건너뛰고 아래 읽기 검사만 한다
        hashes = ",".join(res.headers.get_all("x-goog-hash") or [])     # crc32c 와 md5 가 따로 온다
        want = next((p.strip()[4:] for p in hashes.split(",") if p.strip().startswith("md5=")), None)
        got = base64.b64encode(md5.digest()).decode()
        if want and want != got:
            raise ValueError(f"MD5 불일치(받은 파일 {got}, 저장소 {want})")
        return {"etag": res.headers.get("ETag"), "last_modified": res.headers.get("Last-Modified"), "md5": got}


def update(dest: Path, url: str = URL, *, source: Path | None = None, timeout: float = 120) -> str:
    """'updated' 또는 'unchanged'. 실패하면 예외를 내고, 기존 파일은 그대로, 이유는 메타에 남는다."""
    meta = read_meta(dest)
    meta["checked_at"] = _now()
    fd, tmp_name = tempfile.mkstemp(prefix=".all.zip.", dir=dest.parent)
    tmp = Path(tmp_name)
    try:
        with os.fdopen(fd, "wb") as out:
            if source is not None:
                with open(source, "rb") as f:
                    shutil.copyfileobj(f, out)
                got = {"etag": None, "last_modified": None, "md5": None, "source": str(source)}
            else:
                got = _download(url, meta.get("etag") if dest.exists() else None, out, timeout)
                if got is not None:
                    got["source"] = url
        if got is None:
            meta["last_error"] = None
            return "unchanged"
        if not load_advisories(tmp):
            raise ValueError("PyPI 공지가 한 건도 없다")
        os.chmod(tmp, 0o644)                         # mkstemp 는 0600 으로 만든다
        prev = dest.with_name(dest.name + ".prev")
        if dest.exists():
            prev.unlink(missing_ok=True)
            try:
                os.link(dest, prev)                  # 바로 전 파일을 하나 남긴다(되돌릴 때 이름만 바꾸면 된다)
            except OSError:
                pass                                 # 하드 링크를 못 만드는 곳이면 남기지 않고 바꾼다
        os.replace(tmp, dest)
        meta.update(got, fetched_at=meta["checked_at"], last_error=None)
        return "updated"
    except Exception as e:
        meta["last_error"] = f"{type(e).__name__}: {e}"[:300]
        raise
    finally:
        tmp.unlink(missing_ok=True)
        _write_meta(dest, meta)


def next_wait(checked_at: str | None, hours: float, now: datetime) -> float:
    """마지막 확인 뒤 hours 가 지났으면 0, 아니면 남은 초."""
    if not checked_at:
        return 0
    left = hours * 3600 - (now - datetime.fromisoformat(checked_at)).total_seconds()
    return max(0.0, left)


def main(argv=None) -> int:
    from depmap.app import OSV_ZIP
    ap = argparse.ArgumentParser(description="OSV PyPI 덤프를 받아 바꾼다")
    ap.add_argument("--from", dest="source", type=Path, help="밖에서 받아 온 all.zip 을 들인다(폐쇄망)")
    ap.add_argument("--url", default=URL)
    args = ap.parse_args(argv)
    if args.source is not None and not args.source.is_file():
        print(f"파일이 없다: {args.source}", file=sys.stderr)    # 명령 오타는 받기 실패로 기록하지 않는다
        return 2
    OSV_ZIP.parent.mkdir(parents=True, exist_ok=True)
    try:
        result = update(OSV_ZIP, args.url, source=args.source)
    except Exception as e:
        print(f"실패, 기존 파일을 그대로 둔다: {e}", file=sys.stderr)
        return 1
    print({"updated": "새 자료로 바꿨다", "unchanged": "바뀐 것이 없다"}[result])
    if result == "updated":
        base = os.environ.get("DEPMAP_URL", "http://127.0.0.1:8110")
        try:
            urllib.request.urlopen(urllib.request.Request(base + "/api/refresh", method="POST"), timeout=300).close()
            print("떠 있는 depmap 이 다시 읽었다")
        except urllib.error.HTTPError as e:
            print(f"depmap 이 다시 읽다가 실패했다(응답 {e.code}). 로그를 본다")
        except OSError:
            print("depmap 이 떠 있지 않다. 다음에 띄울 때 새 자료를 읽는다")
    return 0


if __name__ == "__main__":
    sys.exit(main())
