"""받아 둔 OSV 덤프(생태계별 all.zip)로 설치 버전을 대조한다. 대조 중에는 외부에 요청하지 않는다."""
import json
import math
import zipfile
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path

from packaging.utils import canonicalize_name
from packaging.version import InvalidVersion, Version


@dataclass(frozen=True)
class Advisory:
    id: str
    aliases: tuple[str, ...]
    summary: str
    modified: str
    severity: str | None
    events: tuple[tuple[dict, ...], ...]   # 이 패키지에 해당하는 ECOSYSTEM 범위들
    versions: tuple[str, ...]
    severity_given: bool = False           # 공지에 등급 글자가 적혀 있었나(False 면 CVSS 벡터로 계산한 값)


@dataclass(frozen=True)
class Finding:
    ids: tuple[str, ...]          # 같은 취약점의 번호들(GHSA·PYSEC·CVE), 대표 번호가 맨 앞
    summary: str
    severity: str | None
    fixed: str | None             # 지금 버전보다 높은 수정 버전 중 가장 낮은 것. 없으면 None
    malicious: bool               # OSV MAL: 악성 패키지 공지
    modified: str


def _v(s: str) -> Version | None:
    try:
        return Version(s)
    except InvalidVersion:
        return None


def affected(events: list[dict], versions: list[str], version: str) -> bool | None:
    """OSV 범위 판정. 버전을 해석할 수 없으면 None(알 수 없음)."""
    if version in versions:
        return True
    v = _v(version)
    if v is None:
        return None
    points = []
    for ev in events:
        (kind, raw), = ev.items()
        at = Version("0") if raw == "0" else _v(raw)
        if at is None:
            return None
        points.append((at, kind))
    hit = False
    for at, kind in sorted(points, key=lambda p: p[0]):
        if kind == "introduced" and v >= at:
            hit = True
        elif kind in ("fixed", "limit") and v >= at:
            hit = False
        elif kind == "last_affected" and v > at:
            hit = False
    return hit


_CVSS3 = {"AV": {"N": .85, "A": .62, "L": .55, "P": .2}, "AC": {"L": .77, "H": .44},
          "UI": {"N": .85, "R": .62}, "CIA": {"H": .56, "L": .22, "N": 0}}


def _cvss3_rating(vector: str) -> str | None:
    """CVSS 3.x 기본 점수(명세 7절 공식)를 계산해 등급으로 바꾼다. 읽을 수 없으면 None."""
    try:
        m = dict(part.split(":") for part in vector.split("/")[1:])
        changed = m["S"] == "C"
        pr = {"N": .85, "L": .68 if changed else .62, "H": .5 if changed else .27}[m["PR"]]
        iss = 1 - (1 - _CVSS3["CIA"][m["C"]]) * (1 - _CVSS3["CIA"][m["I"]]) * (1 - _CVSS3["CIA"][m["A"]])
        impact = 7.52 * (iss - .029) - 3.25 * (iss - .02) ** 15 if changed else 6.42 * iss
        expl = 8.22 * _CVSS3["AV"][m["AV"]] * _CVSS3["AC"][m["AC"]] * pr * _CVSS3["UI"][m["UI"]]
    except (KeyError, ValueError):
        return None
    if impact <= 0:
        return None
    raw = min((1.08 if changed else 1) * (impact + expl), 10)
    score = math.ceil(round(raw * 100000) / 10000) / 10          # 명세의 Roundup: 소수 첫째 자리로 올림
    return "CRITICAL" if score >= 9 else "HIGH" if score >= 7 else "MEDIUM" if score >= 4 else "LOW"


def _severity(rec: dict) -> str | None:
    """공지에 적힌 등급을 쓰고, 없으면 CVSS 3.x 벡터로 계산한다. 그 밖의 형식(CVSS 4 등)은 미상(None)."""
    db = (rec.get("database_specific") or {}).get("severity")
    if db:
        return str(db).upper()
    for s in rec.get("severity") or []:
        if s.get("type") == "CVSS_V3":
            return _cvss3_rating(str(s.get("score", "")))
    return None


def load_advisories(zip_path: Path) -> dict[str, list[Advisory]]:
    """패키지 이름(정규화) → 그 패키지에 걸린 공지. 철회된 공지는 뺀다."""
    db = defaultdict(list)
    with zipfile.ZipFile(zip_path) as z:
        for name in z.namelist():
            rec = json.loads(z.read(name))
            if rec.get("withdrawn"):
                continue
            for aff in rec.get("affected", []):
                pkg = aff.get("package", {})
                if pkg.get("ecosystem") != "PyPI":
                    continue
                ranges = tuple(tuple(r["events"]) for r in aff.get("ranges", []) if r.get("type") == "ECOSYSTEM")
                db[canonicalize_name(pkg["name"])].append(Advisory(
                    rec["id"], tuple(rec.get("aliases", [])), rec.get("summary") or rec.get("details", "")[:200],
                    rec.get("modified", ""), _severity(rec), ranges, tuple(aff.get("versions", [])),
                    bool((rec.get("database_specific") or {}).get("severity"))))
    return dict(db)


def match(db: dict[str, list[Advisory]], name: str, version: str) -> list[Finding]:
    hits = []
    for a in db.get(canonicalize_name(name), []):
        if any(affected(list(ev), list(a.versions), version) for ev in a.events) or \
                (not a.events and version in a.versions):
            hits.append(a)
    # 별칭이 겹치는 공지는 한 취약점으로 묶는다
    groups: list[tuple[set[str], list[Advisory]]] = []
    for a in hits:
        keys = {a.id, *a.aliases}
        merged = [g for g in groups if g[0] & keys]
        for g in merged:
            groups.remove(g)
            keys |= g[0]
        groups.append((keys, [a, *[x for g in merged for x in g[1]]]))
    v = _v(version)
    out = []
    for keys, advs in groups:
        primary = sorted(advs, key=lambda a: (not a.id.startswith("GHSA"), a.id))[0]
        fixes = sorted({_v(raw) for a in advs for ev in a.events for e in ev
                        for k, raw in e.items() if k == "fixed" and _v(raw) and v and _v(raw) > v})
        # 공지에 적힌 등급을 먼저 쓰고(GHSA 우선), 없을 때만 CVSS 벡터로 계산한 등급을 쓴다
        ordered = sorted(advs, key=lambda a: (not a.id.startswith("GHSA"), a.id))
        sev = next((a.severity for a in ordered if a.severity_given), None) or \
            next((a.severity for a in ordered if a.severity), None)
        out.append(Finding(
            (primary.id, *sorted(keys - {primary.id})), primary.summary, sev,
            str(fixes[0]) if fixes else None, primary.id.startswith("MAL-"), max(a.modified for a in advs)))
    return sorted(out, key=lambda f: f.ids[0])


def scan(db: dict[str, list[Advisory]], nodes) -> list[tuple[object, Finding]]:
    return [(n, f) for n in sorted(nodes, key=lambda n: (n.name, n.version)) for f in match(db, n.name, n.version)]
