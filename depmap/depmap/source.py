"""대상 저장소를 읽기만 한다. checkout·fetch 없이 지정한 커밋의 파일을 git 객체에서 꺼낸다."""
import subprocess
from pathlib import Path


def _git(repo: Path, *args: str) -> str:
    return subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True,
                          check=True, timeout=60).stdout


def read_at(repo: Path, ref: str, path: str) -> str:
    return _git(repo, "show", f"{ref}:{path}")


def resolve(repo: Path, ref: str) -> str:
    """ref 를 커밋 해시로 바꾼다. 결과마다 어느 커밋을 읽었는지 남기기 위해 쓴다."""
    return _git(repo, "rev-parse", "--short=8", f"{ref}^{{commit}}").strip()
