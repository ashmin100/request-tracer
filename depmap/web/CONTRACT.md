# 화면 ↔ API 약속

화면은 `web/` 의 정적 파일 세 묶음으로 나뉜다. 서로의 파일은 고치지 않는다.

| 파일 | 맡은 일 |
|---|---|
| `web/graph.js` | 그래프 그리기만. DOM 은 받은 container 안에서만 만든다 |
| `web/index.html`, `web/style.css`, `web/app.js` | 나머지 화면 전부. API 호출은 여기서만 한다 |
| `web/tokens.css` | 색·글꼴 변수(Blueprint 색 값). 둘 다 읽기만 한다 |
| `web/vendor/*.min.js` | d3 모듈(UMD, 전역 `d3`). index.html 이 아래 순서로 불러온다 |

```html
<script src="/static/vendor/d3-dispatch.min.js"></script>
<script src="/static/vendor/d3-quadtree.min.js"></script>
<script src="/static/vendor/d3-timer.min.js"></script>
<script src="/static/vendor/d3-force.min.js"></script>
<script src="/static/vendor/d3-selection.min.js"></script>
<script src="/static/vendor/d3-color.min.js"></script>
<script src="/static/vendor/d3-interpolate.min.js"></script>
<script src="/static/vendor/d3-ease.min.js"></script>
<script src="/static/vendor/d3-transition.min.js"></script>
<script src="/static/vendor/d3-drag.min.js"></script>
<script src="/static/vendor/d3-zoom.min.js"></script>
<script src="/static/graph.js"></script>
<script src="/static/app.js"></script>
```

## graph.js 가 내놓는 것

```js
const g = window.DepGraph.create(container, {
  onSelect(id | null),   // 점 클릭(빈 곳 클릭이면 null)
  onHover(id | null),
  onExpand(id),          // 점 더블클릭 — 이웃 펼치기
});
g.setData({nodes, edges});     // /api/graph 응답 그대로. 이미 있던 점은 자리를 유지한다
g.setVisible(node => bool);    // 필터. false 인 점과 그 선은 그리지 않고 배치 계산에서도 뺀다
g.setHighlight(Set<id> | null);// 묶음 계산 결과 등 강조할 점. null 이면 해제
g.select(id | null);           // 선택 표시 + 화면 가운데로 부드럽게 이동
g.fit();                       // 보이는 점 전체가 들어오게
g.resize();                    // container 크기 바뀐 뒤
g.destroy();
```

## 데이터 모양

점(node) — `/api/graph/{project}` 의 `nodes[]`, `/api/package` 의 parents·children 항목도 같은 필드를 가진다.

```json
{"id": "multidict@6.7.1", "name": "multidict", "version": "6.7.1",
 "kind": "root | direct | transitive", "linux": true, "dev": false,
 "findings": 1, "severity": 2, "new": false, "imports": 0}
```
- `severity`: 0 공지 없음, 1 LOW 또는 등급 미상, 2 MODERATE, 3 HIGH, 4 CRITICAL → 색 `--sev-0`-`--sev-4`
- `new`: 지난 실행 뒤 새로 생긴 공지가 있음 → `--new`
- `dev`: 개발용으로만 설치됨, `linux`: 리눅스 x86_64 에 설치됨(false 면 다른 OS 전용)

선(edge) — 부모가 자식을 요구한다(방향: source → target).

```json
{"source": "aiohttp@3.13.2", "target": "multidict@6.7.1",
 "marker": null, "extra": null, "group": null, "linux": true}
```

## API

| 경로 | 응답 |
|---|---|
| `GET /api/overview` | `{projects: [{id, label, ref, commit, services[], packages, runtime, vulnerable, findings, new_findings, baseline, mismatched[]}]}` |
| `GET /api/status` | `{osv: {modified, size, packages}, refreshed_at}` (ISO 시각) |
| `POST /api/refresh` | 다시 읽은 뒤 overview 와 같은 모양 |
| `GET /api/search?q=` | `[{name, projects[], severity}]` 최대 30개 |
| `GET /api/graph/{project}` | 전체 `{nodes, edges}` (리눅스 설치 대상만) |
| `GET /api/graph/{project}?focus=&depth=1-3` | 그 패키지 주변 N단계 |
| `GET /api/package/{name}` | `{name, usages: [프로젝트별]}`, 없으면 404 |
| `GET /api/findings/{project}` | 공지 평면 목록(수정일 내림차순) |
| `GET /api/vulnerable` | 영향 패키지 목록(프로젝트 합산) |
| `POST /api/plan` | 묶음 계산. 1-20초 걸린다 |

`/api/package` 의 usage 한 개:
```json
{"project": "deep-cowork-ai", "label": "Deep Cowork AI 서버", "commit": "838d6b0d",
 "versions": [node...], "scope": "runtime | dev | null", "constraint": "==3.13.2 | null",
 "constraint_group": null, "installed": "3.13.2 | null",
 "parents": [node + {marker, extra, group, linux}], "children": [같음],
 "imports": [{"module": "aiohttp", "path": "services/x.py", "line": 18}],
 "findings": [{"version": "3.13.2", "ids": ["GHSA-…", "CVE-…"], "summary": "…", "severity": "HIGH",
               "fixed": "3.14.4 | null", "malicious": false, "modified": "2026-11-20T10:11:08Z", "new": false}],
 "suggested_target": "aiohttp>=3.14.4 | null", "unfixed": 0}
```

`/api/findings/{project}` 의 항목: `{name, version, ids, summary, severity, severity_rank, fixed, malicious, modified, new, runtime}`

`POST /api/plan` 요청 `{project, targets: ["aiohttp>=3.14.4"], exclude_newer: "2026-11-17" | null}`, 응답:
```json
{"ok": true, "commit": "23d39b13", "targets": [...], "exclude_newer": null,
 "relaxed": ["yarl"],
 "diff": {"changed": {"aiohttp": ["3.13.2", "3.14.4"]}, "added": {"x": "1.0"}, "removed": {}},
 "blockers": [["pandasai>=3.0.0b10", "pillow>=10.1.0,<11.0.0"]],
 "message": "uv 오류 원문(실패 때)", "seconds": 1.2,
 "error": "계산 자체를 못 한 이유 | null",
 "imports": {"yarl": [{"module", "path", "line"}]}}
```
- `relaxed`: 해석을 위해 우리 pyproject 에서 고정을 푼 패키지 = 함께 올려야 하는 것
- `blockers`: 실패 때 막는 조건 `[요구하는 쪽, 요구 조건]`
