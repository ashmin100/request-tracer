#!/usr/bin/env python3
"""운영 화면 정적 데모(site/)를 만든다. Vercel 은 site/ 를 루트로 올리므로 site/index.html 이 첫 화면이다.

화면은 web/ 의 index.html·app.js·styles.css·tooltip.js·map.js·map.css·deps.js·deps.css·ov.js·ov.css 를 그대로 복사하고, index.html 에만 데모 안내 줄과
site/ 에서 손으로 관리하는 static-api.js·tour.js·tour.css·motion.js·motion.css·embed.js 를 끼운다(빌드가 덮어쓰지 않는다).
static-api.js 가 /api/* 호출을 data/*.json 으로 돌려주며 요청 목록을 기록 재생으로 흘려 보내고, tour.js 가 단계별 안내(튜토리얼)를,
motion.js 가 화면 전환 움직임을 맡는다. embed.js 는 ?embed=1 일 때 화면 하나만 iframe 에 넣는 모드다.
data/ 는 실행할 때 분석 API 에서 새로 떠서 통째로 바꾼다. 다시 실행하면 그 시점의 최신 기록으로 갱신된다.

  python3 scripts/build_site_demo.py --since "2026-12-02 15:30"
  python3 scripts/build_site_demo.py --traces ids.txt --compare id1,id2 --compare id3,id4
  python3 scripts/build_site_demo.py --since "2026-12-02 15:30" --until "2026-12-02 17:07" --traces ids.txt
  python3 scripts/build_site_demo.py --fill-details   # 지금 data/ 에 빠진 요청 상세만 더한다

패키지 의존성 탭 데이터(data/deps/)는 analyzer 가 넘겨주는 depmap 에서 뜬다. 주변 그래프는 패키지·단계마다 뜨면 너무 커서
lock 의 노드·간선 전체만 뜨고 static-deps.js 가 depmap 과 같은 계산을 한다(scripts/check_site_deps.mjs 로 실제 응답과 비교).
서비스 지도는 주소(route)·노드로 거른 결과도 조합마다 떠 둔다.

요청 상세는 목록의 모든 요청을 담는다. 그중 종류별로 고른 요청(--traces 가 없을 때)만 로그 줄과 안내 줄 목록에 들어간다.
data/manifest.json 의 tour 에 안내(튜토리얼)가 가리킬 대표 요청 id 를 이름 붙여 남긴다(느린 요청·원인 많은 요청 등).
평소 기준은 화면 기본값(최근 7일·같은 구간·300건)으로만 뜬다. 결과에 비밀 모양 문자열이 있으면 data/ 를 바꾸지 않고 실패한다.
표준 라이브러리만 쓴다.
"""

from __future__ import annotations

import argparse
import json
import re
import shutil
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from collections import OrderedDict
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from html import escape as html_escape
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
WEB = ROOT / "web"
DEPS_WEB = ROOT / "depmap" / "web"
OUT = ROOT / "site"
BL = {"baseline_window": "168", "baseline_max_traces": "300"}  # app.js 의 평소 기준 기본값
HOUR_US = 3600 * 10**6
LIST_LIMIT = 500  # 분석 API 목록 한 번의 상한
LIST_CAP = 100  # 화면이 받는 목록 길이(분석 API 기본 limit)
SKILLS = [
    ("pdf · anthropics/skills", "https://github.com/anthropics/skills/tree/main/skills/pdf"),
    ("playwright-cli · microsoft", "https://github.com/microsoft/playwright-cli"),
    ("agent-browser · vercel-labs", "https://github.com/vercel-labs/agent-browser"),
]
KIND_LABEL = {
    "web_search": "웹 검색", "skill_doc": "스킬로 문서 만들기", "docsbot": "문서함 챗봇", "continuation": "대화 이어 가기",
    "table_tool_fail": "표 분석 · 도구 실패", "precheck": "사전 검사", "in_progress": "진행 중", "picked": "고른 요청",
    "tour:slow": "가장 느린 요청", "tour:many_causes": "원인 가장 많음", "tour:hidden_tool_failure": "도구가 오류를 결과로 넘김",
    "tour:precheck_blocked": "사전 검사 차단", "tour:in_progress": "진행 중",
}
SECRET_PATTERNS = [
    ("JWT", re.compile(r"eyJ[\w-]{8,}\.[\w-]{8,}\.[\w-]{8,}")),
    ("Bearer", re.compile(r"(?i)\bbearer\s+(?!\[REDACTED\])[\w.~+/=-]{12,}")),
    ("tvly-", re.compile(r"\btvly-[A-Za-z0-9_-]{8,}")),
    ("sk-", re.compile(r"\bsk-(?:proj-|ant-)?[A-Za-z0-9_-]{16,}")),
    ("AKIA", re.compile(r"\bAKIA[0-9A-Z]{16}\b")),
    # password=값, "password": "값". 가림 표시·빈 값·코드에서 읽어 오는 식은 뺀다
    ("password", re.compile(
        r"(?i)\b(?:password|passwd|pwd|secret|api_?key|access_?token|client_secret)\\?[\"']?\s*[=:]\s*\\?[\"']?"
        r"(?!\[REDACTED\]|\*|\\?[\"']|null\b|none\b|true\b|false\b|os\.|process\.env|getenv|env\[|\$|\{|<|\(|\[|self\.|config|settings|input\(|request)"
        r"[^\s\"',;&}\])\\]{4,}")),
]


class Api:
    def __init__(self, base: str, timeout: float) -> None:
        self.base, self.timeout, self.calls = base.rstrip("/"), timeout, 0

    def get(self, path: str, params: dict | None = None, baseline: bool = True):
        q = {**(params or {}), **(BL if baseline else {})}
        url = f"{self.base}{path}" + (f"?{urllib.parse.urlencode(q)}" if q else "")
        return self._send(urllib.request.Request(url, headers={"Accept": "application/json"}))

    def post(self, path: str, body: dict):
        req = urllib.request.Request(f"{self.base}{path}", data=json.dumps(body).encode(), method="POST",
                                     headers={"Content-Type": "application/json", "Accept": "application/json"})
        return self._send(req)

    def _send(self, req: urllib.request.Request):
        self.calls += 1
        for i in range(4):  # 분석 서버 재시작·연결 끊김은 잠시 뒤 다시. HTTP 오류 응답은 그대로 올린다
            try:
                with urllib.request.urlopen(req, timeout=self.timeout) as r:
                    return json.load(r)
            except urllib.error.HTTPError:
                raise
            except (urllib.error.URLError, ConnectionError, TimeoutError):
                if i == 3:
                    raise
                time.sleep(3 * (i + 1))


def parse_since(v: str | None, now_us: int) -> int:
    if not v:
        return now_us - 24 * HOUR_US
    if re.fullmatch(r"\d+(\.\d+)?h", v):
        return now_us - int(float(v[:-1]) * HOUR_US)
    return int(datetime.fromisoformat(v).timestamp() * 1e6)


def list_traces(api: Api, start: int, end: int) -> list[dict]:
    """기간을 쪼개 가며 목록 상한(500)에 걸리지 않게 전부 읽는다."""
    rows = api.get("/api/traces", {"from": start, "to": end, "limit": LIST_LIMIT})
    if len(rows) < LIST_LIMIT or end - start <= 60 * 10**6:
        return rows
    mid = (start + end) // 2
    out = {r["trace_id"]: r for r in list_traces(api, start, mid) + list_traces(api, mid, end)}
    return list(out.values())


def fault_traces(result_file: Path, in_window: dict[str, dict]) -> "OrderedDict[str, str]":
    """원인 스위치 e2e 결과에서 스위치마다 가장 나중 trace(기간 안에 있는 것만)."""
    found: dict[str, str] = {}
    if result_file.exists():
        for line in result_file.read_text(encoding="utf-8").splitlines():
            m = re.match(r"(\S+)\s+http=.*\btrace=([0-9a-f]{32})", line)
            if m and m.group(2) in in_window:
                found[m.group(1)] = m.group(2)
    return OrderedDict(found)


def fault_questions(script: Path) -> dict[str, str]:
    """e2e 스크립트의 CASES 에서 스위치별 질문. 같은 질문끼리 회차 비교 묶음을 만든다."""
    if not script.exists():
        return {}
    return {m.group(1): m.group(2) for m in re.finditer(r'^\s*"([a-z_]+)\|[A-Z0-9]*\|([^|]*)\|', script.read_text(encoding="utf-8"), re.M)}


def is_web_search(d: dict) -> bool:
    return any(s["name"].startswith("execute_tool") and "search" in str((s.get("attrs") or {}).get("gen_ai.tool.name") or s["name"]).lower()
               for s in d.get("spans") or [])


def makes_file(d: dict) -> bool:
    return any(s["name"] in ("execute_tool write_file", "file.upload") for s in d.get("spans") or [])


def kinds_of(row: dict, d: dict | None) -> list[str]:
    k = []
    causes = set(row.get("causes") or [])
    if d is not None and is_web_search(d):
        k.append("web_search")
    if "R11" in causes or (d is not None and d.get("skills_used") and makes_file(d)):
        k.append("skill_doc")
    if "docsbot" in (row.get("root_name") or "").lower():
        k.append("docsbot")
    if "R8" in causes:
        k.append("table_tool_fail")
    if row.get("precheck_blocked") or row.get("precheck_hits"):
        k.append("precheck")
    if row.get("in_progress"):
        k.append("in_progress")
    return k


def select_traces(api: Api, rows: list[dict], threads: list[dict], faults: "OrderedDict[str, str]",
                  details: dict[str, dict], scan_limit: int) -> "OrderedDict[str, list[str]]":
    """종류마다 가장 최근 한 건. 원인 스위치 trace 는 모두."""
    chosen: OrderedDict[str, list[str]] = OrderedDict()
    add = lambda tid, kind: chosen.setdefault(tid, []).append(kind) if kind not in chosen.get(tid, []) else None  # noqa: E731
    by_id = {r["trace_id"]: r for r in rows}
    newest = sorted(rows, key=lambda r: -r["started_us"])
    for kind in ("precheck", "in_progress", "table_tool_fail", "docsbot"):
        hit = next((r for r in newest if kind in kinds_of(r, None)), None)
        if hit:
            add(hit["trace_id"], kind)
    # 스킬로 문서 만들기(R11 우선)·웹 검색은 상세를 봐야 안다. 채팅 요청을 최근 순으로 훑는다
    r11 = next((r for r in newest if "R11" in (r.get("causes") or [])), None)
    if r11:
        add(r11["trace_id"], "skill_doc")
    cands = [r for r in newest if "chat" in (r.get("root_name") or "").lower() and r.get("span_count", 0) >= 5]
    for r in cands[:scan_limit]:
        if all(any(k in v for v in chosen.values()) for k in ("web_search", "skill_doc")):
            break
        d = details.setdefault(r["trace_id"], api.get(f"/api/traces/{r['trace_id']}"))
        for k in kinds_of(r, d):
            if k in ("web_search", "skill_doc") and not any(k in v for v in chosen.values()):
                add(r["trace_id"], k)
    for th in threads:  # 최근 대화부터. 요청 2건 이상인 대화의 마지막 두 요청
        if th.get("requests", 0) >= 2:
            reqs = [x for x in sorted(th["_detail"].get("requests") or [], key=lambda x: x["started_us"]) if x["trace_id"] in by_id]
            if len(reqs) >= 2:
                for x in reqs[-2:]:
                    add(x["trace_id"], "continuation")
                break
    for fault, tid in faults.items():
        add(tid, f"fault:{fault}")
    return chosen


def tour_picks(rows: list[dict]) -> dict[str, str | None]:
    """안내(튜토리얼)가 가리킬 대표 요청. 없으면 None."""
    done = [r for r in rows if not r.get("in_progress") and not r.get("cancelled")]
    first = lambda f: next((r["trace_id"] for r in rows if f(r)), None)  # noqa: E731  rows 는 최근 순
    slow = max(done, key=lambda r: r["total_ms"])["trace_id"] if done else None
    return {
        "slow": slow,
        # 원인 수가 같으면 느린 요청과 다른 요청을 고른다
        "many_causes": max(done, key=lambda r: (len(r.get("causes") or []), r["trace_id"] != slow, r["started_us"]))["trace_id"]
        if any(r.get("causes") for r in done) else None,
        "hidden_tool_failure": first(lambda r: "R11" in (r.get("causes") or [])),
        "precheck_blocked": first(lambda r: r.get("precheck_blocked")),
        "in_progress": first(lambda r: r.get("in_progress")),
    }


def label_of(kinds: list[str]) -> str:
    return " · ".join(f"원인 스위치 {k[6:]}" if k.startswith("fault:") else KIND_LABEL.get(k, k) for k in kinds)


def compare_presets(rows: list[dict], chosen: dict, faults: dict, questions: dict, manual: list[list[str]]) -> list[dict]:
    """같은 질문을 보낸 요청끼리 두 묶음. 원인 스위치 질문이 먼저, 없으면 질문 앞부분이 같은 요청."""
    if manual:
        return [{"ids": ids, "label": f"고른 {len(ids)}건"} for ids in manual]
    out: list[dict] = []
    by_q: dict[str, list[str]] = {}
    for fault, tid in faults.items():
        if questions.get(fault):
            by_q.setdefault(questions[fault], []).append((fault, tid))
    for q, xs in sorted(by_q.items(), key=lambda kv: -len(kv[1])):
        if len(xs) >= 2:
            xs = sorted(xs, key=lambda x: x[0] != "none")[:3]  # 스위치 없음(none)을 기준으로 넣는다
            out.append({"ids": [t for _, t in xs], "label": "같은 질문 · " + " / ".join(f for f, _ in xs)})
    if len(out) < 2:
        groups: dict[str, list[dict]] = {}
        for r in rows:
            if r.get("query_preview") and not r.get("in_progress"):
                groups.setdefault(r["query_preview"], []).append(r)
        used = {t for c in out for t in c["ids"]}
        ranked = sorted(groups.items(), key=lambda kv: (-sum(r["trace_id"] in chosen for r in kv[1]), -len(kv[1])))
        for q, rs in ranked:
            ids = [r["trace_id"] for r in sorted(rs, key=lambda r: (r["trace_id"] not in chosen, -r["started_us"]))
                   if r["trace_id"] not in used][:3]
            if len(ids) >= 2:
                out.append({"ids": ids, "label": f"같은 질문 · {q[:24]}"})
            if len(out) >= 2:
                break
    return out[:2]


def secret_hits(folder: Path) -> list[str]:
    hits = []
    for p in sorted(folder.rglob("*")):
        if not p.is_file() or p.suffix not in (".json", ".html"):
            continue
        text = p.read_text(encoding="utf-8", errors="replace")
        for name, rx in SECRET_PATTERNS:
            for m in rx.finditer(text):
                s = m.group(0)
                hits.append(f"{p.relative_to(folder)}: {name}: {s[:12]}…({len(s)}자)")
    return hits


def build_index(label: str, home_url: str) -> str:
    html = (WEB / "index.html").read_text(encoding="utf-8")
    banner = f"""<div class="demo-banner" role="note"><b>정적 데모 · {label} 실제 개발 서버 기록</b>
  <span class="demo-sub demo-rp" id="demoReplay"><i aria-hidden="true"></i><span class="rp-t">기록 재생</span><button type="button" hidden></button></span>
  <details id="demoPicks"><summary>상세가 담긴 요청</summary><ul id="demoPickList"></ul></details>
  {f'<a href="{html_escape(home_url)}">소개 페이지로</a>' if home_url else ''}</div>
<div class="demo-note" id="demoNote" role="status" hidden></div>
"""
    style = """<link rel="stylesheet" href="tour.css">
<link rel="stylesheet" href="motion.css">
<script src="embed.js"></script>
<style>
.demo-banner{display:flex;align-items:center;gap:14px;height:36px;box-sizing:border-box;padding:0 16px;white-space:nowrap;background:var(--ink);color:var(--bg);font-size:13px;position:sticky;top:0;z-index:30}
.nav{top:36px}
@media (min-width:761px){.nav{height:calc(100vh - 36px)}}
@media (max-width:560px){.demo-banner{gap:10px;padding:0 10px;font-size:12px}.demo-banner > b,.demo-banner details{display:none}}
@media (max-width:760px){.lstwrap table{min-width:0}.lstwrap td{white-space:normal}.lstwrap td.nmcell{display:block;text-align:left}.lstwrap td.nmcell::before{display:block}.lstwrap .qp{max-width:none}}
.demo-banner a{color:inherit}
.demo-banner .demo-sub{opacity:.75}
.demo-banner details{position:relative}
.demo-banner summary{cursor:pointer;text-decoration:underline}
.demo-banner ul{position:absolute;top:calc(100% + 6px);left:0;margin:0;padding:10px 14px 10px 28px;width:min(560px,calc(100vw - 32px));max-height:60vh;overflow:auto;background:var(--bg);color:var(--ink);border:1px solid var(--line);border-radius:10px;box-shadow:0 8px 24px rgba(16,20,24,.18);line-height:1.7}
.demo-banner ul span{color:var(--mute)}
.demo-banner > a{margin-left:auto}
.demo-note{padding:8px 16px;background:var(--panel);border-bottom:1px solid var(--line);font-size:13px}
.demo-note a{color:inherit}
.demo-skpick{display:flex;flex-wrap:wrap;align-items:center;gap:6px;margin:8px 0}
</style>
"""
    for old, new in (("</head>", style + "</head>"), ("<body>\n", "<body>\n" + banner),
                     ('<script src="app.js"></script>', '<script src="static-deps.js"></script>\n<script src="static-api.js"></script>\n<script src="app.js"></script>\n<script src="tour.js"></script>\n<script src="motion.js"></script>')):
        if old not in html:
            raise SystemExit(f"web/index.html 에서 끼울 자리를 찾지 못했다: {old!r}")
        html = html.replace(old, new, 1)
    return html


# 공개 데모에 사내 서버 주소가 남지 않게 중립 이름으로 바꾼다
HOST_ALIASES = {"192.168.1.51": "internal-llm", "192.168.1.84": "internal-embedding"}


def capture_route_maps(api: Api, data: dict, win: dict) -> dict[str, str]:
    """서비스 지도에서 주소를 고르면 화면이 route(와 고른 노드 node)를 붙여 다시 부른다. 조합마다 떠 둔다. 키는 「주소\t노드」(노드 없이 고르면 빈칸)."""
    whole = data["service-map.json"] or {}
    keys = {(r["route"], "") for n in whole.get("nodes") or [] for r in n.get("routes") or []}
    keys |= {(r["route"], n["name"]) for n in whole.get("nodes") or [] for r in n.get("routes") or []}
    out = {}
    for i, (route, node) in enumerate(sorted(keys)):
        out[f"{route}\t{node}"] = f"map/{i}.json"
        data[out[f"{route}\t{node}"]] = api.get("/api/service-map", {**win, "route": route, **({"node": node} if node else {})})
    print(f"서비스 지도 주소 조합 {len(out)}개")
    return out


def capture_deps(api: Api, data: dict) -> list[str]:
    """패키지 의존성 탭 데이터. 프로젝트마다 lock 의 노드·간선 전체를 모은다: 전체 그래프(리눅스 설치 대상)에서 시작해
    이름마다 주변 1단계를 불러 새 이름이 안 나올 때까지 넓힌다. 패키지 상세는 이름마다 한 파일."""
    get = lambda p, q=None: api.get(f"/api/deps/{p}", q, baseline=False)  # noqa: E731
    try:
        ov = get("overview")
    except (urllib.error.HTTPError, urllib.error.URLError) as e:
        raise SystemExit(f"depmap 을 읽지 못했다(analyzer /api/deps): {e}")
    data["deps/overview.json"], data["deps/status.json"] = ov, get("status")
    names: set[str] = set()
    ids = []
    for proj in ov["projects"]:
        pid = proj["id"]
        q = urllib.parse.quote(pid, safe="")
        full = get(f"graph/{q}")
        nodes = {n["id"]: n for n in full["nodes"]}
        edges: dict[str, dict] = {}
        seen = {n["name"] for n in full["nodes"]}
        todo = sorted(seen)
        while todo:
            g = get(f"graph/{q}", {"focus": todo.pop(), "depth": 1})
            for n in g["nodes"]:
                nodes.setdefault(n["id"], n)
                if n["name"] not in seen:
                    seen.add(n["name"])
                    todo.append(n["name"])
            for e in g["edges"]:
                edges.setdefault(json.dumps(e, sort_keys=True), e)
        data[f"deps/graph/{pid}.json"] = {"nodes": sorted(nodes.values(), key=lambda n: n["id"]), "edges": list(edges.values())}
        data[f"deps/findings/{pid}.json"] = get(f"findings/{q}")
        names |= seen
        ids.append(pid)
        print(f"의존성 {pid}: 노드 {len(nodes)}개 · 간선 {len(edges)}개")
    for name in sorted(names):
        data[f"deps/package/{name}.json"] = get(f"package/{urllib.parse.quote(name, safe='')}")
    return ids


def map_trace_ids(data: dict) -> set[str]:
    """서비스 지도(주소 조합 포함)가 누를 수 있게 가리키는 요청. 질문 없는 추적(서버 기동 등)도 들어 있어 요청 목록에 없을 수 있다."""
    out = set()
    for name, v in data.items():
        if name == "service-map.json" or name.startswith("map/"):
            for n in (v or {}).get("nodes") or []:
                out |= {t["trace_id"] for t in n.get("slow_traces") or [] if t.get("trace_id")}
            if ((v or {}).get("flow") or {}).get("trace_id"):
                out.add(v["flow"]["trace_id"])
    return out


def other_meta(row: dict) -> dict:
    """고르지 않은 요청의 메타. 안내 줄의 「상세가 담긴 요청」 목록에는 넣지 않는다(pick: false)."""
    return {"label": "", "kinds": [], "pick": False, "preview": (row.get("query_preview") or row.get("root_name") or "")[:60]}


def capture_trace(api: Api, tid: str, meta: dict, data: dict, d: dict | None = None,
                  logs: tuple[list[str], list[str]] | None = None) -> dict:
    """요청 한 건의 상세와 구간별 평소 분포(logs 를 주면 로그 줄도)를 data 에 넣고 meta 에 파일 이름을 적는다."""
    d = d or api.get(f"/api/traces/{tid}")
    meta["file"] = f"trace/{tid}.json"
    data[meta["file"]] = d
    if logs:
        default_files, all_files = logs
        meta["logs"] = f"logs/{tid}.json"
        try:
            data[meta["logs"]] = {
                "default_files": default_files,
                "default": api.get(f"/api/traces/{tid}/logs", {"files": ",".join(default_files), "archive": 0}, baseline=False),
                "all": api.get(f"/api/traces/{tid}/logs", {"files": ",".join(all_files), "archive": 1}, baseline=False),
            }
        except urllib.error.HTTPError as e:
            print(f"  로그 못 읽음 {tid[:8]}: HTTP {e.code}")
            del meta["logs"]
    keys = sorted({(s["name"], s.get("service") or "") for s in d.get("spans") or [] if not s.get("in_progress")})

    def dist(k):
        p = {"name": k[0], "trace_id": tid, **({"service": k[1]} if k[1] else {})}
        try:
            return f"{k[0]}\t{k[1]}", api.get("/api/stats/spans/distribution", p)
        except urllib.error.HTTPError:
            return f"{k[0]}\t{k[1]}", None
    with ThreadPoolExecutor(4) as ex:
        meta["dist"] = f"spandist/{tid}.json"  # dist/ 는 .gitignore 에 걸린다
        data[meta["dist"]] = {k: v for k, v in ex.map(dist, keys) if v is not None}
    return meta


def fill_details(api: Api) -> int:
    """지금 data/ 는 그대로 두고, 목록에 있는데 상세가 없는 요청만 받아 더한다. 로그 줄은 받지 않는다."""
    folder = OUT / "data"
    manifest = json.loads((folder / "manifest.json").read_text(encoding="utf-8"))
    rows = json.loads((folder / "traces.json").read_text(encoding="utf-8"))
    now = manifest["taken_at_us"]  # 처음 뜰 때처럼 평소 기준을 기록 끝에서 7일로 잰다
    BL.pop("baseline_window", None)
    BL.update(baseline_from_us=str(now - 168 * HOUR_US), baseline_to_us=str(now))
    new: dict[str, object] = {}
    added = [r for r in rows if r["trace_id"] not in manifest["traces"]]
    for r in added:
        manifest["traces"][r["trace_id"]] = capture_trace(api, r["trace_id"], other_meta(r), new)
        print(f"  {r['trace_id'][:8]} {r.get('root_name') or ''}")
    if not added:
        print("빠진 상세 없음")
        return 0
    tmp = OUT / "data.fill"
    shutil.rmtree(tmp, ignore_errors=True)
    for name, v in new.items():
        dump(tmp / name, v)
    hits = secret_hits(tmp)
    if hits:
        print("비밀 모양 문자열이 있어 멈춘다(data/ 는 그대로):", *hits[:30], sep="\n  ", file=sys.stderr)
        return 1
    for f in (x for x in tmp.rglob("*") if x.is_file()):
        (folder / f.relative_to(tmp)).parent.mkdir(parents=True, exist_ok=True)
        f.replace(folder / f.relative_to(tmp))
    shutil.rmtree(tmp)
    dump(folder / "manifest.json", manifest)
    print(f"상세 {len(added)}건 더함 · API 호출 {api.calls}회")
    return 0


def refresh_analysis(api: Api) -> int:
    """지금 data/ 의 기간·요청은 그대로 두고, 원인 규칙이 들어가는 자료만 다시 받는다.

    다시 받는 것: 요청 목록, 현황, 오류, 서비스 지도(주소 조합 포함), 대화, 요청 상세, 회차 비교.
    지도가 가리키는 요청 중 상세가 없는 것은 더한다.
    두는 것: 스킬 점검(다시 받으면 GitHub 를 다시 읽는다), 패키지 의존성, 서버 로그 줄, 구간 분포, 보안·지표.
    """
    folder = OUT / "data"
    manifest = json.loads((folder / "manifest.json").read_text(encoding="utf-8"))
    now, since = manifest["taken_at_us"], manifest["since_us"]
    BL.pop("baseline_window", None)
    BL.update(baseline_from_us=str(now - 168 * HOUR_US), baseline_to_us=str(now))
    win = {"from": since, "to": now}
    rows = sorted(list_traces(api, since, now), key=lambda r: -r["started_us"])
    if not {r["trace_id"] for r in rows} <= set(manifest["traces"]):
        print("요청 목록이 담긴 상세와 달라 멈춘다(data/ 는 그대로). 기록이 지워졌거나 기간이 다르다", file=sys.stderr)
        return 1
    data: dict[str, object] = {"traces.json": rows}
    for path in ("/api/overview", "/api/errors", "/api/service-map", "/api/threads"):
        data[manifest["files"][path]] = api.get(path, win)
    old_threads = manifest["threads"]
    for th in data[manifest["files"]["/api/threads"]]:
        if th["chatroom_id"] not in old_threads:
            print(f"대화 목록이 달라 멈춘다: {th['chatroom_id']}", file=sys.stderr)
            return 1
        data[old_threads[th["chatroom_id"]]] = api.get(f"/api/threads/{urllib.parse.quote(th['chatroom_id'], safe='')}", win)
    if capture_route_maps(api, data, win) != manifest["maps"]:
        print("서비스 지도 주소 조합이 달라 멈춘다", file=sys.stderr)
        return 1
    for tid, meta in manifest["traces"].items():
        data[meta["file"]] = api.get(f"/api/traces/{tid}")
    for tid in sorted(map_trace_ids(data) - set(manifest["traces"])):
        manifest["traces"][tid] = capture_trace(api, tid, other_meta({}), data)
        print(f"  지도가 가리키는 요청 상세 더함 {tid[:8]}")
    for c in manifest["compare"]:
        data[c["file"]] = api.post("/api/compare", {"trace_ids": c["ids"]})
    tour = tour_picks(rows)
    if tour != manifest["tour"]:
        print("튜토리얼이 가리키는 요청이 바뀐다:", {k: (manifest["tour"].get(k), v) for k, v in tour.items() if manifest["tour"].get(k) != v},
              "\n튜토리얼 문구를 함께 확인해야 해서 멈춘다(data/ 는 그대로)", file=sys.stderr)
        return 1
    tmp = OUT / "data.refresh"
    shutil.rmtree(tmp, ignore_errors=True)
    for name, v in data.items():
        dump(tmp / name, v)
    hits = secret_hits(tmp)
    if hits:
        print("비밀 모양 문자열이 있어 멈춘다(data/ 는 그대로):", *hits[:30], sep="\n  ", file=sys.stderr)
        return 1
    for f in (x for x in tmp.rglob("*") if x.is_file()):
        f.replace(folder / f.relative_to(tmp))
    shutil.rmtree(tmp)
    dump(folder / "manifest.json", manifest)
    print(f"원인 자료 {len(data)}개 다시 받음 · API 호출 {api.calls}회")
    return 0


def dump(path: Path, data) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(data, ensure_ascii=False, separators=(",", ":"))
    for host, alias in HOST_ALIASES.items():
        text = text.replace(host, alias)
    path.write_text(text, encoding="utf-8")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--analyzer", default="http://127.0.0.1:8104")
    ap.add_argument("--since", help='기록 시작: "2026-12-02 15:30" 또는 "6h"(지금부터 거슬러). 기본 24h')
    ap.add_argument("--until", help='기록 끝: --since 와 같은 형식. 기본 지금')
    ap.add_argument("--traces", type=Path, help="상세를 담을 trace id 목록 파일(한 줄에 하나, # 주석). 없으면 종류별로 고른다")
    ap.add_argument("--compare", action="append", default=[], help="회차 비교 묶음: id,id[,id]. 두 번까지")
    ap.add_argument("--faults", type=Path, default=ROOT / "log" / "e2e" / "result.txt", help="원인 스위치 e2e 결과")
    ap.add_argument("--label", help="안내 줄의 날짜(기본: 오늘 MM-DD)")
    ap.add_argument("--home-url", default="", help="안내 줄 오른쪽 「소개 페이지로」 링크 주소. 기본은 링크 없음")
    ap.add_argument("--max-mb", type=float, default=15.0)
    ap.add_argument("--scan", type=int, default=40, help="웹 검색·스킬 요청을 찾으려고 상세를 열어 볼 최근 채팅 요청 수")
    ap.add_argument("--timeout", type=float, default=180)
    ap.add_argument("--fill-details", action="store_true", help="지금 data/ 를 두고 목록에 있는데 상세가 없는 요청만 더한다")
    ap.add_argument("--refresh-analysis", action="store_true", help="지금 data/ 의 기간·요청을 두고 원인 규칙이 들어가는 자료만 다시 받는다")
    a = ap.parse_args()

    api = Api(a.analyzer, a.timeout)
    if a.fill_details:
        return fill_details(api)
    if a.refresh_analysis:
        return refresh_analysis(api)
    now = parse_since(a.until, int(time.time() * 1e6)) if a.until else int(time.time() * 1e6)
    since = parse_since(a.since, now)
    if a.until:  # 평소 기준(최근 7일)도 지금이 아니라 기록 끝에서 거슬러 잰다. 안 그러면 그 뒤에 쌓인 기록이 평소 값이 된다
        BL.pop("baseline_window")
        BL.update(baseline_from_us=str(now - 168 * HOUR_US), baseline_to_us=str(now))
    win = {"from": since, "to": now}
    t0 = time.time()
    print(f"기간 {datetime.fromtimestamp(since / 1e6):%m-%d %H:%M} ~ {datetime.fromtimestamp(now / 1e6):%m-%d %H:%M}")

    rows = sorted(list_traces(api, since, now), key=lambda r: -r["started_us"])
    by_id = {r["trace_id"]: r for r in rows}
    print(f"요청 목록 {len(rows)}건")
    fixed = {  # 화면이 기간 없이 부르는 것은 같은 기간으로 떠 둔다
        "/api/overview": ("overview.json", win), "/api/errors": ("errors.json", win),
        "/api/security/egress": ("security-egress.json", win), "/api/security/precheck": ("security-precheck.json", win),
        "/api/security/report": ("security-report.json", win),
        "/api/threads": ("threads.json", win), "/api/service-map": ("service-map.json", win),
        "/api/metrics/llm": ("metrics-llm.json", win), "/api/stats/spans": ("stats-spans.json", {}),
        "/api/logs/sources": ("logs-sources.json", None), "/api/skills/recommend": ("skills-recommend.json", None),
    }
    data: dict[str, object] = {"traces.json": rows}
    for path, (name, params) in fixed.items():
        data[name] = api.get(path, params or {}, baseline=params is not None)
    maps = capture_route_maps(api, data, win)
    deps_projects = capture_deps(api, data)
    threads = data["threads.json"]
    thread_files: dict[str, str] = {}
    for i, th in enumerate(threads):
        th["_detail"] = api.get(f"/api/threads/{urllib.parse.quote(th['chatroom_id'], safe='')}", win)
        thread_files[th["chatroom_id"]] = f"thread/{i}.json"
        data[thread_files[th["chatroom_id"]]] = th["_detail"]

    details: dict[str, dict] = {}
    faults = fault_traces(a.faults, by_id)
    if a.traces:
        ids = [x.split("#")[0].strip() for x in a.traces.read_text(encoding="utf-8").splitlines()]
        chosen: OrderedDict[str, list[str]] = OrderedDict((i, []) for i in ids if re.fullmatch(r"[0-9a-f]{32}", i))
        rev = {v: k for k, v in faults.items()}
        for tid in chosen:
            details[tid] = api.get(f"/api/traces/{tid}")
            row = by_id.get(tid) or {"root_name": details[tid].get("root_name"), "causes": [c["rule_id"] for c in details[tid].get("causes") or []]}
            chosen[tid] = kinds_of(row, details[tid]) + ([f"fault:{rev[tid]}"] if tid in rev else []) or ["picked"]
    else:
        chosen = select_traces(api, rows, threads, faults, details, a.scan)
    for th in threads:
        th.pop("_detail", None)
    tour = tour_picks(rows)
    for name, tid in tour.items():
        if tid:
            chosen.setdefault(tid, []).append(f"tour:{name}")
    presets = compare_presets(rows, chosen, faults, fault_questions(ROOT / "examples" / "e2e_faults.sh"),
                              [c.split(",") for c in a.compare[:2]])

    src = data["logs-sources.json"] or {}
    services = src.get("services") or []
    default_files = sorted({f for s in services for f in s.get("files_default") or []})
    all_files = sorted({f for s in services for f in s.get("files_allowed") or []})
    traces_meta: dict[str, dict] = {}
    logs = (default_files, all_files) if src.get("enabled") and all_files else None
    for tid, kinds in chosen.items():
        meta = capture_trace(api, tid, {"label": label_of(kinds), "kinds": kinds}, data, details.get(tid), logs)
        meta["preview"] = ((by_id.get(tid) or {}).get("query_preview") or data[meta["file"]].get("root_name") or "")[:60]
        traces_meta[tid] = meta
        print(f"  {tid[:8]} {meta['label']:<28} 구간 이름 {len(data[meta['dist']])}개")
    # 고르지 않은 요청도 상세는 담는다. 안 담으면 목록·데이터 보안·지도에서 눌렀을 때 「찾을 수 없음」이 뜬다
    for r in rows:
        if r["trace_id"] not in traces_meta:
            traces_meta[r["trace_id"]] = capture_trace(api, r["trace_id"], other_meta(r), data, details.get(r["trace_id"]))
    for tid in sorted(map_trace_ids(data) - set(traces_meta)):
        traces_meta[tid] = capture_trace(api, tid, other_meta({}), data)

    cmp_meta = []
    for i, c in enumerate(presets):
        data[f"compare/{i}.json"] = api.post("/api/compare", {"trace_ids": c["ids"]})
        cmp_meta.append({**c, "file": f"compare/{i}.json"})
    skills_meta = []
    for i, (label, url) in enumerate(SKILLS):
        data[f"skills/{i}.json"] = api.post("/api/skills/check", {"url": url})
        skills_meta.append({"label": label, "url": url, "file": f"skills/{i}.json"})

    manifest = {
        "taken_at_us": now, "since_us": since, "label": a.label or time.strftime("%m-%d"), "list_cap": LIST_CAP,
        "metrics_source": None, "tour": tour, "traces": traces_meta, "threads": thread_files, "compare": cmp_meta, "skills": skills_meta,
        "files": {path: name for path, (name, _) in fixed.items()}, "maps": maps, "deps": deps_projects,
    }
    try:
        manifest["metrics_source"] = api.get("/healthz", baseline=False).get("metrics_source")
    except (urllib.error.URLError, ValueError):
        pass

    # 용량: 넘으면 로그 큰 요청부터 뺀다
    size = lambda k: size_of(data[k])  # noqa: E731
    total = sum(size(k) for k in data) + size_of(manifest)
    limit = int(a.max_mb * 1024 * 1024)
    for tid in sorted((t for t in traces_meta if "logs" in traces_meta[t]), key=lambda t: -size(traces_meta[t]["logs"])):
        if total <= limit:
            break
        total -= size(traces_meta[tid]["logs"])
        del data[traces_meta[tid].pop("logs")]
        print(f"  용량 때문에 로그 뺌: {tid[:8]}")
    data["manifest.json"] = manifest

    tmp = OUT / "data.new"
    shutil.rmtree(tmp, ignore_errors=True)
    for name, v in data.items():
        dump(tmp / name, v)
    index = build_index(manifest["label"], a.home_url)
    (tmp / "index.html.new").write_text(index, encoding="utf-8")
    hits = secret_hits(tmp)
    if hits:
        print("비밀 모양 문자열이 있어 멈춘다(data/ 는 그대로):", *hits[:30], sep="\n  ", file=sys.stderr)
        return 1
    (tmp / "index.html.new").unlink()
    (OUT / "index.html").write_text(index, encoding="utf-8")
    for f in ("app.js", "styles.css", "tooltip.js", "map.js", "map.css", "deps.js", "deps.css", "ov.js", "ov.css", "logo.png", "favicon.png"):
        shutil.copyfile(WEB / f, OUT / f)
    assets = OUT / "deps-assets"  # 의존성 탭이 /deps-assets 에서 읽는 depmap 그래프 그리기 파일과 d3(라이선스 포함)
    shutil.rmtree(assets, ignore_errors=True)
    (assets / "vendor").mkdir(parents=True)
    shutil.copyfile(DEPS_WEB / "graph.js", assets / "graph.js")
    for f in (DEPS_WEB / "vendor").iterdir():
        shutil.copyfile(f, assets / "vendor" / f.name)
    shutil.rmtree(OUT / "data", ignore_errors=True)
    tmp.rename(OUT / "data")

    mb = sum(p.stat().st_size for p in (OUT / "data").rglob("*") if p.is_file()) / 1024 / 1024
    print("안내용 대표 요청:", ", ".join(f"{k}={(v or '없음')[:8]}" for k, v in tour.items()))
    print(f"상세 {len(traces_meta)}건 · 대화 {len(thread_files)}개 · 비교 {len(cmp_meta)}묶음 · 스킬 {len(skills_meta)}개")
    print(f"data/ {mb:.2f} MB · 파일 {sum(1 for p in (OUT / 'data').rglob('*') if p.is_file())}개 · API 호출 {api.calls}회 · {time.time() - t0:.0f}초")
    return 0


def size_of(v) -> int:
    return len(json.dumps(v, ensure_ascii=False, separators=(",", ":")).encode())


if __name__ == "__main__":
    sys.exit(main())
