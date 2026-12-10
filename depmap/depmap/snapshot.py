"""프로젝트 하나의 스냅숏: 의존 관계, 리눅스 설치 대상, import 위치, 공지 대조, 지난 실행과의 차이."""
import json
import os
import tomllib
from dataclasses import dataclass, field
from pathlib import Path

from depmap.imports import find_imports, installed_owners, installed_versions, map_to_distributions, \
    python_sources_at, top_level_names
from depmap.lock import LINUX_X86_64, Lock, Node, parse_lock
from depmap.osv import Finding, match
from depmap.source import read_at, resolve

ROOT = Path(__file__).resolve().parents[1]
SEVERITY_RANK = {"CRITICAL": 4, "HIGH": 3, "MODERATE": 2, "MEDIUM": 2, "LOW": 1}


@dataclass(frozen=True)
class ProjectConfig:
    id: str
    label: str
    repo: Path
    ref: str
    lock: str
    subdir: str
    python: Path
    services: tuple[str, ...] = ()


@dataclass
class Snapshot:
    cfg: ProjectConfig
    commit: str
    lock: Lock
    linux: set[Node]                       # 리눅스 x86_64 에 설치되는 노드(개발용 포함)
    runtime: set[Node]                     # 그중 실행용
    imports: dict[str, list]               # 배포 이름 → import 위치
    findings: dict[Node, list[Finding]]
    installed: dict[str, str]              # 읽은 설치 환경의 버전
    new_keys: set[str] = field(default_factory=set)
    baseline: bool = False                 # 이번이 첫 실행(기준선)인가


def load_projects(path: Path = ROOT / "projects.toml") -> list[ProjectConfig]:
    data = tomllib.loads(path.read_text())
    return [ProjectConfig(p["id"], p["label"], Path(p["repo"]), p["ref"], p["lock"], p.get("subdir", ""),
                          Path(p["python"]), tuple(p.get("services", ()))) for p in data["project"]]


def finding_key(node: Node, f: Finding) -> str:
    return f"{node.name}@{node.version}#{f.ids[0]}"


def severity_rank(sev: str | None) -> int:
    """공지 한 건의 등급 순위. 등급 미상도 1 이다(0 은 공지가 없는 패키지만 뜻한다)."""
    return SEVERITY_RANK.get((sev or "").upper(), 1)


def build(cfg: ProjectConfig, db: dict, state_dir: Path | None = None) -> Snapshot:
    state_dir = Path(state_dir or os.environ.get("DEPMAP_STATE_DIR") or ROOT / "data" / "state")
    commit = resolve(cfg.repo, cfg.ref)
    lock = parse_lock(read_at(cfg.repo, commit, cfg.lock))
    linux = lock.reachable(LINUX_X86_64, include_dev=True)
    runtime = lock.reachable(LINUX_X86_64, include_dev=False)
    files = python_sources_at(cfg.repo, commit, cfg.subdir)
    owners = installed_owners(cfg.python) if cfg.python.exists() else {}
    imports = map_to_distributions(find_imports(files, top_level_names(files)), owners)
    installed = installed_versions(cfg.python) if cfg.python.exists() else {}
    findings = {}
    for n in linux:
        if n is not lock.root:
            hits = match(db, n.name, n.version)
            if hits:
                findings[n] = hits
    snap = Snapshot(cfg, commit, lock, linux, runtime, imports, findings, installed)

    # 지난 실행과 비교해 새로 생긴 (패키지, 버전, 공지)만 표시한다. 첫 실행은 기준선으로만 저장한다
    state_dir.mkdir(parents=True, exist_ok=True)
    state = state_dir / f"{cfg.id}.json"
    keys = {finding_key(n, f) for n, fs in findings.items() for f in fs}
    if state.exists():
        snap.new_keys = keys - set(json.loads(state.read_text())["keys"])
    else:
        snap.baseline = True
    state.write_text(json.dumps({"commit": commit, "keys": sorted(keys)}, ensure_ascii=False))
    return snap
