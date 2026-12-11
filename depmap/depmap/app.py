"""로컬 웹 서버. 127.0.0.1 에만 연다(scripts/run.sh)."""
import logging
import os
import threading
from collections import deque
from contextlib import asynccontextmanager
from dataclasses import asdict
from datetime import date, datetime, timezone
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from packaging.requirements import InvalidRequirement, Requirement
from packaging.utils import canonicalize_name
from packaging.version import Version
from pydantic import BaseModel, Field

from depmap.lock import LINUX_X86_64
from depmap.osv import load_advisories
from depmap.osv_update import next_wait, read_meta, update
from depmap.plan import plan
from depmap.snapshot import ROOT, Snapshot, build, finding_key, load_projects, severity_rank

WEB = ROOT / "web"
OSV_ZIP = ROOT / "data" / "osv" / "PyPI" / "all.zip"


def _finding(snap: Snapshot, node, f) -> dict:
    return {"ids": list(f.ids), "summary": f.summary, "severity": f.severity, "fixed": f.fixed,
            "malicious": f.malicious, "modified": f.modified, "new": finding_key(node, f) in snap.new_keys}


def _node(snap: Snapshot, n) -> dict:
    lock = snap.lock
    fs = snap.findings.get(n, [])
    direct = any(e.parent is lock.root and e.child is n for e in lock.parents_of(n.name))
    return {"id": f"{n.name}@{n.version}", "name": n.name, "version": n.version,
            "kind": "root" if n is lock.root else ("direct" if direct else "transitive"),
            "linux": n in snap.linux, "dev": n in snap.linux and n not in snap.runtime,
            "findings": len(fs), "severity": max((severity_rank(f.severity) for f in fs), default=0),
            "new": any(finding_key(n, f) in snap.new_keys for f in fs),
            "imports": len(snap.imports.get(n.name, []))}


def _edge(e) -> dict:
    return {"source": f"{e.parent.name}@{e.parent.version}", "target": f"{e.child.name}@{e.child.version}",
            "marker": e.marker, "extra": e.extra, "group": e.group, "linux": e.applies(LINUX_X86_64)}


class PlanRequest(BaseModel):
    project: str
    targets: list[str] = Field(min_length=1, max_length=10)
    exclude_newer: str | None = Field(default=None, pattern=r"^\d{4}-\d{2}-\d{2}$")


def _iso(ts: float) -> str:
    return datetime.fromtimestamp(ts, timezone.utc).isoformat()


def create_app() -> FastAPI:
    state = {"snaps": {}, "db": None, "refreshed_at": None, "latest": None}
    lock = threading.Lock()

    def refresh():
        with lock:
            state["db"] = load_advisories(OSV_ZIP)
            # 자료가 언제 것인지는 파일 시각이 아니라 가장 최근에 바뀐 공지로 본다(복사해 온 옛 파일도 걸러진다)
            state["latest"] = max((a.modified for advs in state["db"].values() for a in advs), default=None)
            state["snaps"] = {c.id: build(c, state["db"]) for c in load_projects()}
            state["refreshed_at"] = _iso(datetime.now(timezone.utc).timestamp())

    def auto_update(hours: float, stop: threading.Event):
        wait = next_wait(read_meta(OSV_ZIP).get("checked_at"), hours, datetime.now(timezone.utc))
        while not stop.wait(wait):
            try:
                if update(OSV_ZIP) == "updated":
                    refresh()
            except Exception as e:      # 이유는 메타 파일에 남고 /api/status 가 보여 준다
                logging.getLogger("depmap").warning("OSV 자동 받기 실패: %s", e)
            wait = hours * 3600

    @asynccontextmanager
    async def lifespan(_app):
        refresh()
        stop = threading.Event()
        hours = float(os.environ.get("DEPMAP_OSV_AUTO_HOURS") or 0)   # 회사 밖으로 접속하므로 켤 때만 돈다
        if hours > 0:
            threading.Thread(target=auto_update, args=(hours, stop), daemon=True).start()
        yield
        stop.set()

    app = FastAPI(title="depmap", lifespan=lifespan)

    def snaps() -> dict[str, Snapshot]:
        return state["snaps"]

    def snap_or_404(pid: str) -> Snapshot:
        if pid not in snaps():
            raise HTTPException(404, "프로젝트가 없다")
        return snaps()[pid]

    @app.get("/api/overview")
    def overview():
        out = []
        for s in snaps().values():
            out.append({"id": s.cfg.id, "label": s.cfg.label, "ref": s.cfg.ref, "commit": s.commit,
                        "services": list(s.cfg.services),
                        "packages": len(s.linux) - 1, "runtime": len(s.runtime) - 1,
                        "vulnerable": len(s.findings), "findings": sum(len(v) for v in s.findings.values()),
                        "new_findings": len(s.new_keys), "baseline": s.baseline,
                        "mismatched": sorted(n.name for n in s.runtime if n is not s.lock.root
                                             and s.installed and s.installed.get(n.name) not in (None, n.version))})
        return {"projects": out}

    @app.get("/api/status")
    def status():
        st = OSV_ZIP.stat()
        meta = read_meta(OSV_ZIP)
        latest = state["latest"][:10] if state["latest"] else None
        age = (datetime.now(timezone.utc).date() - date.fromisoformat(latest)).days if latest else None
        limit = int(os.environ.get("DEPMAP_OSV_STALE_DAYS") or 7)
        return {"osv": {"modified": _iso(st.st_mtime), "size": st.st_size, "packages": len(state["db"]),
                        "latest": latest, "age_days": age, "stale": age is None or age > limit, "stale_days": limit,
                        "checked_at": meta.get("checked_at"), "last_error": meta.get("last_error")},
                "refreshed_at": state["refreshed_at"]}

    @app.post("/api/refresh")
    def do_refresh():
        refresh()
        return overview()

    @app.get("/api/search")
    def search(q: str = ""):
        q = canonicalize_name(q.strip()) if q.strip() else ""
        hits: dict[str, dict] = {}
        for s in snaps().values():
            for n in s.lock.nodes:
                if q and q in n.name:
                    h = hits.setdefault(n.name, {"name": n.name, "projects": [], "severity": 0})
                    h["projects"].append(s.cfg.id)
                    h["severity"] = max(h["severity"], max((severity_rank(f.severity) for f in s.findings.get(n, [])), default=0))
        return sorted(hits.values(), key=lambda h: (not h["name"].startswith(q), h["name"]))[:30]

    @app.get("/api/package/{name}")
    def package(name: str):
        name = canonicalize_name(name)
        usages = []
        for s in snaps().values():
            nodes = s.lock.nodes_named(name)
            if not nodes:
                continue
            rc = s.lock.root_constraints.get(name)
            fs = [{"version": n.version, **_finding(s, n, f)} for n in nodes for f in s.findings.get(n, [])]
            fixed = [f["fixed"] for f in fs if f["fixed"]]
            usages.append({
                "project": s.cfg.id, "label": s.cfg.label, "commit": s.commit,
                "versions": [_node(s, n) for n in nodes],
                "scope": s.lock.scope(name, LINUX_X86_64),
                "constraint": rc.specifier if rc else None, "constraint_group": rc.group if rc else None,
                "installed": s.installed.get(name),
                "parents": [{**_node(s, e.parent), **{k: v for k, v in _edge(e).items() if k in ("marker", "extra", "group", "linux")}}
                            for e in s.lock.parents_of(name)],
                "children": [{**_node(s, e.child), **{k: v for k, v in _edge(e).items() if k in ("marker", "extra", "group", "linux")}}
                             for n in nodes for e in s.lock.edges if e.parent is n],
                "imports": [asdict(i) for i in s.imports.get(name, [])],
                "findings": fs,
                "suggested_target": f"{name}>={max(fixed, key=Version)}" if fixed else None,
                "unfixed": sum(f["fixed"] is None for f in fs),
            })
        if not usages:
            raise HTTPException(404, "어느 프로젝트에도 없는 패키지다")
        return {"name": name, "usages": usages}

    @app.get("/api/graph/{pid}")
    def graph(pid: str, focus: str | None = None, depth: int = 1):
        s = snap_or_404(pid)
        if focus is None:
            keep = set(s.linux)
        else:
            start = s.lock.nodes_named(canonicalize_name(focus))
            if not start:
                raise HTTPException(404, "이 프로젝트에 없는 패키지다")
            keep, queue = set(start), deque((n, 0) for n in start)
            while queue:
                n, d = queue.popleft()
                if d >= min(depth, 3):
                    continue
                for e in s.lock.edges:
                    other = e.child if e.parent is n else e.parent if e.child is n else None
                    if other is not None and other not in keep:
                        keep.add(other)
                        queue.append((other, d + 1))
        edges = [_edge(e) for e in s.lock.edges if e.parent in keep and e.child in keep]
        return {"nodes": [_node(s, n) for n in keep], "edges": edges}

    @app.get("/api/findings/{pid}")
    def findings(pid: str):
        s = snap_or_404(pid)
        rows = [{"name": n.name, "version": n.version, **_finding(s, n, f),
                 "severity_rank": severity_rank(f.severity), "runtime": n in s.runtime}
                for n, fs in s.findings.items() for f in fs]
        return sorted(rows, key=lambda r: r["modified"] or "", reverse=True)

    @app.get("/api/vulnerable")
    def vulnerable():
        rows: dict[str, dict] = {}
        for s in snaps().values():
            for n, fs in s.findings.items():
                r = rows.setdefault(n.name, {"name": n.name, "projects": [], "findings": 0, "severity": 0, "new": 0, "fixed": set()})
                r["projects"].append({"project": s.cfg.id, "version": n.version, "runtime": n in s.runtime})
                r["findings"] += len(fs)
                r["severity"] = max(r["severity"], max(severity_rank(f.severity) for f in fs))
                r["new"] += sum(finding_key(n, f) in s.new_keys for f in fs)
                r["fixed"] |= {f.fixed for f in fs if f.fixed}
        for r in rows.values():
            r["fixed"] = sorted(r["fixed"])
        return sorted(rows.values(), key=lambda r: (-r["severity"], -r["findings"], r["name"]))

    @app.post("/api/plan")
    def run_plan(req: PlanRequest):
        s = snap_or_404(req.project)
        try:
            for t in req.targets:
                Requirement(t)
        except InvalidRequirement as e:
            raise HTTPException(422, f"목표 조건을 읽을 수 없다: {e}")
        r = plan(s.cfg.repo, s.commit, req.targets, exclude_newer=req.exclude_newer)
        out = asdict(r)
        names = set(r.diff.changed) | set(r.diff.added)
        out["imports"] = {n: [asdict(i) for i in s.imports.get(n, [])] for n in sorted(names) if s.imports.get(n)}
        return out

    if WEB.exists():
        app.mount("/static", StaticFiles(directory=WEB), name="static")

        @app.get("/")
        def index():
            return FileResponse(WEB / "index.html")

    return app
