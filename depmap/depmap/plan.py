"""함께 올릴 묶음 계산.

버전 조건을 직접 풀지 않고, 복사본에서 uv 로 다시 잠가 본 뒤 전후 잠금 파일을 비교한다.
해석이 실패하면 uv 메시지에서 우리 pyproject 의 상한 고정(==, <, ~=)을 찾아 풀고 다시 시도한다.
다른 패키지가 막고 있으면(예: pandasai 의 pillow<11) 그 조건을 보고하고 멈춘다.

작업은 depmap/work/ 아래 임시 폴더에서만 한다. 대상 저장소와 /opt/venv, 공용 uv 캐시는 건드리지 않는다.
"""
import json
import os
import re
import shutil
import subprocess
import threading
import time
import tomllib
import uuid
from dataclasses import dataclass, field
from pathlib import Path

from packaging.requirements import Requirement
from packaging.utils import canonicalize_name

from depmap.lock import Lock, parse_lock
from depmap.source import read_at, resolve

ROOT = Path(__file__).resolve().parents[1]
WORK = ROOT / "work"
_one_at_a_time = threading.Lock()     # 해석은 한 번에 하나만. 동시에 여러 개를 돌려 CPU·PyPI 를 몰아 쓰지 않는다
UPWARD = ("==", "===", "<", "<=", "~=")


@dataclass
class Diff:
    changed: dict[str, tuple[str, str]] = field(default_factory=dict)
    added: dict[str, str] = field(default_factory=dict)
    removed: dict[str, str] = field(default_factory=dict)


@dataclass
class Failure:
    project_requires: dict[str, str]           # 메시지에 나온 "우리 프로젝트가 직접 건 조건"
    requires: list[tuple[str, str]]            # "A depends on B" 쌍


@dataclass
class PlanResult:
    ok: bool
    commit: str
    targets: list[str]
    exclude_newer: str | None
    relaxed: list[str] = field(default_factory=list)
    diff: Diff = field(default_factory=Diff)
    blockers: list[tuple[str, str]] = field(default_factory=list)
    message: str = ""
    seconds: float = 0.0
    error: str | None = None      # 계산 자체를 못 했을 때의 이유(시간 초과, 파일 없음 등). 해석이 안 풀린 것과 구분한다


def _quoted(text: str, value: str) -> str:
    for q in ('"', "'"):
        if f"{q}{value}{q}" in text:
            return f"{q}{value}{q}"
    raise ValueError(f"pyproject 에서 {value!r} 를 찾지 못했다")


def _replace_dep(text: str, old: str, new: str) -> str:
    lit = _quoted(text, old)
    new_lit = f"'{new}'" if lit[0] == "'" and "'" not in new else json.dumps(new, ensure_ascii=False)
    return text.replace(lit, new_lit, 1)


def _root_deps(text: str) -> dict[str, str]:
    return {canonicalize_name(Requirement(s).name): s for s in tomllib.loads(text)["project"].get("dependencies", [])}


def _with_specifier(raw: str, specifier: str) -> str:
    r = Requirement(raw)
    extras = f"[{','.join(sorted(r.extras))}]" if r.extras else ""
    marker = f"; {r.marker}" if r.marker else ""
    return f"{r.name}{extras}{specifier}{marker}"


def apply_targets(text: str, targets: list[str]) -> tuple[str, list[str]]:
    """목표 조건을 넣는다. 직접 의존성은 조건을 바꾸고, 전이 의존성은 constraint-dependencies 로 건다."""
    deps = _root_deps(text)
    upgrade, constraints = [], []
    for t in targets:
        req = Requirement(t)
        name = canonicalize_name(req.name)
        upgrade.append(name)
        if name in deps:
            text = _replace_dep(text, deps[name], _with_specifier(deps[name], str(req.specifier)))
        else:
            constraints.append(t)
    if constraints:
        line = "constraint-dependencies = " + json.dumps(constraints, ensure_ascii=False)
        if "constraint-dependencies" in text:
            raise NotImplementedError("이미 constraint-dependencies 가 있는 pyproject 는 아직 다루지 않는다")
        if re.search(r"^\[tool\.uv\]\s*$", text, re.M):
            text = re.sub(r"^(\[tool\.uv\]\s*)$", rf"\1\n{line}", text, count=1, flags=re.M)
        else:
            text = text.rstrip("\n") + f"\n\n[tool.uv]\n{line}\n"
    return text, upgrade


def relax(text: str, name: str) -> str:
    """루트 조건에서 버전 조건만 지운다(extras·marker 는 둔다)."""
    raw = _root_deps(text)[canonicalize_name(name)]
    return _replace_dep(text, raw, _with_specifier(raw, ""))


_SPEC = r"(?:===|==|~=|!=|<=|>=|<|>)[^\s,]+(?:,(?:===|==|~=|!=|<=|>=|<|>)[^\s,]+)*"


_NAME = r"[A-Za-z0-9_.\-]+"


def parse_failure(message: str) -> Failure:
    """uv 해석 실패 메시지에서 원래 조건만 뽑는다. "we can conclude that ..." 은 uv 가 끌어낸 결론이라 뺀다."""
    project = {}
    for m in re.finditer(r"(conclude that )?your project depends on (.+?)(?=, we can conclude|\.\s|\.$|$)", message, re.M):
        if m.group(1):
            continue
        for part in m.group(2).split(" and "):
            pm = re.match(rf"({_NAME})(?:\[[^\]]*\])?({_SPEC})?", part.strip())
            if pm:
                project[canonicalize_name(pm.group(1))] = pm.group(2) or ""
    pairs = []
    # "Because all of:\n  pandasai>=1.5.0,<=1.5.14\n  ...\n depend on pillow<11" — 여러 버전 범위를 묶은 문장
    for m in re.finditer(r"(conclude that )?all of:[ \t]*\n((?:[ \t]+\S+[ \t]*\n)+)[ \t]*depend on (\S+)", message):
        if not m.group(1):
            for item in m.group(2).split():
                pairs.append((item, m.group(3).rstrip(".,")))
    for m in re.finditer(rf"(conclude that )?(?:all versions of )?(\S+) depends? on (\S+)", message):
        who = m.group(2).rstrip(".,")
        if not m.group(1) and who != "project":
            pairs.append((who, m.group(3).rstrip(".,")))
    return Failure(project, list(dict.fromkeys(pairs)))


def diff_locks(old: Lock, new: Lock) -> Diff:
    def versions(lock):
        out = {}
        for n in lock.nodes:
            if n is not lock.root:
                out.setdefault(n.name, set()).add(n.version)
        return {k: ",".join(sorted(v)) for k, v in out.items()}
    a, b = versions(old), versions(new)
    return Diff(changed={k: (a[k], b[k]) for k in sorted(a.keys() & b.keys()) if a[k] != b[k]},
                added={k: b[k] for k in sorted(b.keys() - a.keys())},
                removed={k: a[k] for k in sorted(a.keys() - b.keys())})


TOTAL_SECONDS = 600     # 고정 풀기 재시도까지 합친 한 번의 계산 시간 상한. 그동안 다른 계산은 기다린다


def _uv_lock(cwd: Path, exclude_newer: str | None, upgrade: list[str], timeout: float) -> tuple[bool, str]:
    env = dict(os.environ,
               UV_PROJECT_ENVIRONMENT=str(cwd / ".venv-unused"),     # 전역 값(/opt/venv)을 쓰지 않는다
               UV_CACHE_DIR=str(ROOT / ".cache" / "uv"))
    cmd = ["nice", "-n", "10", "uv", "lock"]
    if exclude_newer:
        cmd += ["--exclude-newer", exclude_newer]
    for name in upgrade:
        cmd += ["-P", name]
    p = subprocess.run(cmd, cwd=cwd, env=env, capture_output=True, text=True, timeout=timeout)
    return p.returncode == 0, p.stderr


def plan(repo: Path, ref: str, targets: list[str], exclude_newer: str | None = None, max_relax: int = 6) -> PlanResult:
    started = time.monotonic()
    commit = resolve(repo, ref)
    result = PlanResult(False, commit, targets, exclude_newer)

    def uv(upgrade):
        left = TOTAL_SECONDS - (time.monotonic() - started)
        if left <= 0:
            raise subprocess.TimeoutExpired("uv lock", TOTAL_SECONDS)
        return _uv_lock(work, exclude_newer, upgrade, left)

    with _one_at_a_time:
        work = WORK / f"plan-{uuid.uuid4().hex[:8]}"
        work.mkdir(parents=True)
        try:
            _run(repo, commit, targets, result, work, uv, max_relax)
        except subprocess.TimeoutExpired:
            result.error = f"계산이 {TOTAL_SECONDS}초 안에 끝나지 않았다. 목표를 줄이거나 기준 날짜를 넣어 다시 시도한다"
        except _MissingFile as e:
            result.error = f"{commit} 에서 {e} 를 읽지 못했다"
        except (ValueError, KeyError, NotImplementedError) as e:
            result.error = f"pyproject 를 고치지 못했다: {e}"
        except OSError as e:
            result.error = f"uv 를 실행하지 못했다: {e}"
        finally:
            shutil.rmtree(work, ignore_errors=True)
            result.seconds = round(time.monotonic() - started, 1)
    return result


class _MissingFile(Exception):
    pass


def _run(repo, commit, targets, result, work, uv, max_relax):
    for f in ("pyproject.toml", "uv.lock", ".python-version"):
        try:
            (work / f).write_text(read_at(repo, commit, f))
        except subprocess.CalledProcessError:
            if f != ".python-version":
                raise _MissingFile(f)
    # 기준: 목표 없이 같은 날짜로 다시 잠근 결과. 날짜 때문에 바뀌는 패키지를 비교에서 뺀다
    ok, err = uv([])
    if not ok:
        result.error = "목표를 넣기 전, 지금 상태로 다시 잠그는 것부터 실패했다"
        result.message = err
        return
    base = parse_lock((work / "uv.lock").read_text())
    text, upgrade = apply_targets((work / "pyproject.toml").read_text(), targets)
    target_names = set(upgrade)
    for _ in range(max_relax + 1):
        (work / "pyproject.toml").write_text(text)
        ok, err = uv(upgrade + result.relaxed)
        if ok:
            result.ok = True
            result.diff = diff_locks(base, parse_lock((work / "uv.lock").read_text()))
            break
        f = parse_failure(err)
        deps = _root_deps(text)
        pins = [n for n in f.project_requires
                if n not in target_names and n not in result.relaxed and n in deps
                and any(op in str(Requirement(deps[n]).specifier) for op in UPWARD)]
        if not pins:
            result.blockers = f.requires
            result.message = err
            break
        for n in pins:
            text = relax(text, n)
            result.relaxed.append(n)
    else:
        result.error = f"고정을 {max_relax}번 풀어도 풀리지 않았다"
        result.message = err
