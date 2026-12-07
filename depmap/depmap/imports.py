"""코드가 어떤 패키지를 어디서 import 하는지 찾는다.

잠금 파일에는 import 이름(PIL, yaml, jwt)이 없다. 그래서 설치된 환경을 표준 라이브러리
importlib.metadata.packages_distributions() 로 읽어 import 이름을 배포 이름(pillow, pyyaml, pyjwt)에 맞춘다.
이 대응은 읽은 환경의 설치본 기준이다.
"""
import ast
import json
import logging
import subprocess
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path

from packaging.utils import canonicalize_name

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class ImportSite:
    module: str       # 최상위 import 이름 (import PIL.Image → PIL)
    path: str
    line: int


def python_sources_at(repo: Path, ref: str, subdir: str = "") -> dict[str, str]:
    """ref 시점의 .py 파일 전체를 작업 폴더를 건드리지 않고 git 객체에서 읽는다."""
    listing = subprocess.run(["git", "-C", str(repo), "ls-tree", "-r", "-z", "--name-only", ref, "--", subdir or "."],
                             capture_output=True, check=True, timeout=60).stdout.decode()
    paths = [p for p in listing.split("\0") if p.endswith(".py")]
    batch = subprocess.run(["git", "-C", str(repo), "cat-file", "--batch"],
                           input="".join(f"{ref}:{p}\n" for p in paths).encode(),
                           capture_output=True, check=True, timeout=120).stdout
    files, pos = {}, 0
    for p in paths:
        header_end = batch.index(b"\n", pos)
        size = int(batch[pos:header_end].split()[2])
        start = header_end + 1
        files[p.removeprefix(subdir).lstrip("/") if subdir else p] = batch[start:start + size].decode("utf-8", "replace")
        pos = start + size + 1
    return files


def top_level_names(files: dict[str, str]) -> set[str]:
    """저장소 안의 최상위 모듈 이름. 이 이름의 import 는 외부 패키지가 아니다."""
    return {Path(p).parts[0].removesuffix(".py") for p in files}


def find_imports(files: dict[str, str], local_names: set[str]) -> list[ImportSite]:
    sites = []
    for path, text in files.items():
        try:
            tree = ast.parse(text, filename=path)
        except SyntaxError as e:
            log.warning("구문 오류로 건너뜀: %s (%s)", path, e.msg)
            continue
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                names = [a.name for a in node.names]
            elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
                names = [node.module]
            else:
                continue
            for name in names:
                top = name.split(".")[0]
                if top not in local_names:
                    sites.append(ImportSite(top, path, node.lineno))
    return sorted(set(sites), key=lambda s: (s.path, s.line, s.module))


def installed_owners(python: Path) -> dict[str, list[str]]:
    """python 이 속한 환경의 import 이름 → 배포 이름. 그 환경은 읽기만 한다(-I 로 현재 폴더를 import 경로에서 뺀다)."""
    code = "import importlib.metadata as m, json; print(json.dumps(m.packages_distributions()))"
    out = subprocess.run([str(python), "-I", "-c", code], capture_output=True, text=True, check=True, timeout=60).stdout
    return json.loads(out)


def installed_versions(python: Path) -> dict[str, str]:
    code = ("import importlib.metadata as m, json; "
            "print(json.dumps({d.metadata['Name']: d.version for d in m.distributions()}))")
    out = subprocess.run([str(python), "-I", "-c", code], capture_output=True, text=True, check=True, timeout=60).stdout
    return {canonicalize_name(k): v for k, v in json.loads(out).items()}


def map_to_distributions(sites: list[ImportSite], owners: dict[str, list[str]]) -> dict[str, list[ImportSite]]:
    """배포 이름(정규화) → import 위치. 대응이 없는 이름(표준 라이브러리 등)은 빠진다."""
    by_dist = defaultdict(list)
    for s in sites:
        for dist in owners.get(s.module, []):
            by_dist[canonicalize_name(dist)].append(s)
    return dict(by_dist)
