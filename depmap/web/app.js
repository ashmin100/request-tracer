// 화면 전체(그래프 그리기 제외). API 호출은 여기서만 한다. 약속은 web/CONTRACT.md.
(() => {
  "use strict";

  const SEV_LABEL = ["공지 없음", "낮음", "보통", "높음", "심각"];
  const SEV_RANK = { LOW: 1, MODERATE: 2, MEDIUM: 2, HIGH: 3, CRITICAL: 4 };
  const sevRank = (s) => SEV_RANK[String(s || "").toUpperCase()] || 1;
  const sevVar = (n) => `var(--sev-${n})`;
  const $ = (id) => document.getElementById(id);

  // DOM 을 만들 때 문자열은 항상 textContent 로 넣는다(공지 요약은 외부 자료).
  function h(tag, attrs, ...kids) {
    const el = document.createElement(tag);
    for (const [k, v] of Object.entries(attrs || {})) {
      if (v == null || v === false) continue;
      if (k === "class") el.className = v;
      else if (k === "style") el.style.cssText = v;
      else if (k.startsWith("on")) el.addEventListener(k.slice(2), v);
      else el.setAttribute(k, v === true ? "" : v);
    }
    for (const kid of kids.flat()) {
      if (kid == null || kid === false) continue;
      el.append(kid instanceof Node ? kid : document.createTextNode(String(kid)));
    }
    return el;
  }

  async function api(path, opts) {
    let res;
    try {
      res = await fetch(path, opts);
    } catch (e) {
      const err = new Error("서버에 닿지 않는다. 서버가 켜져 있는지 확인한다.");
      err.status = 0;
      throw err;
    }
    if (!res.ok) {
      let detail = "";
      try { const j = await res.json(); detail = typeof j.detail === "string" ? j.detail : JSON.stringify(j.detail); } catch { /* 본문 없음 */ }
      const err = new Error(detail || `응답 코드 ${res.status}`);
      err.status = res.status;
      throw err;
    }
    return res.json();
  }

  function errorBox(what, err, retry) {
    return h("div", { class: "err", role: "alert" },
      h("strong", {}, what),
      h("span", { class: "detail" }, err && err.message ? err.message : ""),
      retry ? h("button", { type: "button", class: "btn small", onclick: retry }, "다시 시도") : null);
  }

  // ---------- 상태 ----------
  const hp = new URLSearchParams(location.hash.slice(1));
  const state = {
    projects: [],
    project: hp.get("project") || null,
    pkg: hp.get("pkg") || null,          // 선택한 패키지 이름
    mode: hp.get("mode") === "focus" ? "focus" : "all",
    depth: Math.min(3, Math.max(1, parseInt(hp.get("depth"), 10) || 1)),
    focus: null,                          // 주변 보기의 중심 패키지 이름
    data: { nodes: [], edges: [] },
    filters: { sev: new Set(), scope: null, kind: null, newOnly: false, importOnly: false },
    findings: [],                         // 이 프로젝트 공지 평면 목록
    range: null,                          // [시작 월 index, 끝 월 index] (timeline 안)
    rangeIds: null,                       // 구간에 공지가 있는 점 id 집합
    highlight: null,
  };
  state.focus = state.pkg;

  function writeHash() {
    const p = new URLSearchParams();
    if (state.project) p.set("project", state.project);
    if (state.pkg) p.set("pkg", state.pkg);
    p.set("mode", state.mode);
    p.set("depth", String(state.depth));
    history.replaceState(null, "", "#" + p.toString());
  }

  const currentProject = () => state.projects.find((p) => p.id === state.project);

  // ---------- 그래프 ----------
  const graphEl = $("graph");
  const stageMsg = $("stage-msg");
  let graph = null;

  function setStageMsg(content) {
    stageMsg.replaceChildren();
    if (!content) { stageMsg.hidden = true; return; }
    stageMsg.append(...[].concat(content));
    stageMsg.hidden = false;
  }

  function initGraph() {
    if (!window.DepGraph || typeof window.DepGraph.create !== "function") {
      setStageMsg([h("strong", {}, "그래프를 그릴 모듈이 아직 없다"),
        h("span", {}, "graph.js 를 불러오지 못했다. 필터·속성·검색은 그대로 쓸 수 있다.")]);
      return;
    }
    try {
      graph = window.DepGraph.create(graphEl, {
        onSelect: (id) => { if (id) selectPackage(nodeName(id), { fromGraph: true }); else selectPackage(null, { fromGraph: true }); },
        onHover: (id) => showHover(id),
        onExpand: (id) => expandAround(nodeName(id)),
      });
    } catch (e) {
      graph = null;
      setStageMsg(errorBox("그래프를 만들지 못했다", e, null));
    }
    if (graph && "ResizeObserver" in window) new ResizeObserver(() => graph.resize()).observe(graphEl);
  }

  function nodeName(id) {
    const n = state.data.nodes.find((x) => x.id === id);
    return n ? n.name : String(id).replace(/@[^@]*$/, "");
  }

  function showHover(id) {
    const el = $("hover-info");
    el.replaceChildren();
    if (!id) return;
    const n = state.data.nodes.find((x) => x.id === id);
    if (!n) return;
    el.append(h("span", { class: "mono" }, `${n.name} ${n.version}`), " ",
      h("span", { class: "muted" }, n.findings ? `공지 ${n.findings}건, ${SEV_LABEL[n.severity]}` : "공지 없음"));
  }

  let graphToken = 0;
  async function loadGraph() {
    if (!state.project) return;
    const token = ++graphToken;
    const p = encodeURIComponent(state.project);
    let url = `/api/graph/${p}`;
    if (state.mode === "focus") {
      if (!state.focus) {
        state.data = { nodes: [], edges: [] };
        afterData();
        setStageMsg([h("strong", {}, "중심이 될 패키지를 먼저 고른다"),
          h("span", {}, "Ctrl K 로 찾거나 왼쪽 목록에서 고르면 그 주변만 보여 준다.")]);
        return;
      }
      url += `?focus=${encodeURIComponent(state.focus)}&depth=${state.depth}`;
    }
    setStageMsg(h("span", { class: "loading" }, "그래프를 불러오는 중"));
    try {
      const data = await api(url);
      if (token !== graphToken) return;
      state.data = data;
      setStageMsg(null);
      if (!graph) initGraphPlaceholder();
      afterData();
    } catch (e) {
      if (token !== graphToken) return;
      if (state.mode === "focus" && e.status === 404) {
        setStageMsg([h("strong", {}, `이 프로젝트에는 ${state.focus} 가 없다`),
          h("button", { type: "button", class: "btn small", onclick: () => setMode("all") }, "전체 보기로 돌아가기")]);
        return;
      }
      setStageMsg(errorBox("그래프를 불러오지 못했다", e, loadGraph));
    }
  }

  function initGraphPlaceholder() {
    if (!graph && !window.DepGraph) {
      setStageMsg([h("strong", {}, "그래프를 그릴 모듈이 아직 없다"),
        h("span", {}, `점 ${state.data.nodes.length}개, 선 ${state.data.edges.length}개를 받았다. 필터·속성·검색은 그대로 쓸 수 있다.`)]);
    }
  }

  function afterData() {
    if (graph) {
      graph.setData(state.data);
      graph.setVisible(visiblePredicate());
      graph.setHighlight(state.highlight);
      const sel = state.pkg && state.data.nodes.find((n) => n.name === state.pkg);
      graph.select(sel ? sel.id : null);
    }
    recomputeRangeIds();
    renderFacets();
    renderStageInfo();
  }

  // 이웃 펼치기: 그 패키지 1단계 주변을 지금 데이터에 합친다.
  async function expandAround(name) {
    if (!name || !state.project) return;
    try {
      const add = await api(`/api/graph/${encodeURIComponent(state.project)}?focus=${encodeURIComponent(name)}&depth=1`);
      const ids = new Set(state.data.nodes.map((n) => n.id));
      const ek = (e) => `${e.source}\u0000${e.target}`;
      const eks = new Set(state.data.edges.map(ek));
      const nodes = state.data.nodes.concat(add.nodes.filter((n) => !ids.has(n.id)));
      const edges = state.data.edges.concat(add.edges.filter((e) => !eks.has(ek(e))));
      const added = nodes.length - state.data.nodes.length;
      state.data = { nodes, edges };
      setStageMsg(null);
      afterData();
      flashInfo(added ? `${name} 이웃 ${added}개를 더했다` : `${name} 이웃은 이미 모두 보인다`);
    } catch (e) {
      flashInfo(`${name} 이웃을 불러오지 못했다: ${e.message}`);
    }
  }

  let flashTimer = 0;
  function flashInfo(text) {
    renderStageInfo(text);
    clearTimeout(flashTimer);
    flashTimer = setTimeout(() => renderStageInfo(), 4000);
  }

  function renderStageInfo(extra) {
    const el = $("stage-info");
    el.replaceChildren();
    if (extra) { el.append(extra); return; }
    if (state.mode === "focus" && state.focus) {
      el.append("중심 ", h("span", { class: "mono" }, state.focus), `, 점 ${state.data.nodes.length}개`);
    } else if (state.data.nodes.length) {
      el.append(`점 ${state.data.nodes.length}개, 선 ${state.data.edges.length}개`);
    }
  }

  function setMode(mode) {
    if (mode === "focus" && state.pkg) state.focus = state.pkg;
    state.mode = mode;
    document.querySelectorAll("[data-mode]").forEach((b) => b.setAttribute("aria-pressed", String(b.dataset.mode === mode)));
    document.querySelectorAll("[data-depth]").forEach((b) => { b.disabled = mode !== "focus"; });
    writeHash();
    loadGraph();
  }

  function setDepth(d) {
    state.depth = d;
    document.querySelectorAll("[data-depth]").forEach((b) => b.setAttribute("aria-pressed", String(+b.dataset.depth === d)));
    writeHash();
    if (state.mode === "focus") { if (state.pkg) state.focus = state.pkg; loadGraph(); }
  }

  // ---------- 필터 ----------
  function visiblePredicate() {
    const f = state.filters;
    const r = state.rangeIds;
    return (n) =>
      (!f.sev.size || f.sev.has(n.severity)) &&
      (!f.scope || (f.scope === "dev" ? n.dev : !n.dev)) &&
      (!f.kind || n.kind === f.kind) &&
      (!f.newOnly || n.new) &&
      (!f.importOnly || n.imports > 0) &&
      (!r || r.has(n.id));
  }

  const filtersActive = () => {
    const f = state.filters;
    return f.sev.size > 0 || !!f.scope || !!f.kind || f.newOnly || f.importOnly;
  };

  // 사용자가 필터나 시간 구간을 바꿀 때만 부른다. 남은 점이 화면에 차도록 다시 맞춘다.
  function applyFilters() {
    if (graph) { graph.setVisible(visiblePredicate()); graph.fit(); }
    renderFacets();
  }

  function renderFacets() {
    const box = $("facets");
    const nodes = state.data.nodes;
    $("clear-filters").hidden = !filtersActive();
    box.replaceChildren();
    if (!nodes.length) {
      box.append(h("p", { class: "muted" }, state.project ? "보이는 점이 없다." : "프로젝트를 고르면 필터가 나타난다."));
      return;
    }
    const pred = visiblePredicate();
    const shown = nodes.filter(pred).length;
    box.append(h("p", { class: "visible-count" }, h("b", { class: "num" }, String(shown)), ` / ${nodes.length}개 보임`));

    // 심각도
    const sevCount = [0, 0, 0, 0, 0];
    nodes.forEach((n) => sevCount[n.severity]++);
    // 공지 없는 점이 대부분이라 막대 길이는 제곱근 비율로 그린다(숫자는 실제 개수)
    const max = Math.sqrt(Math.max(1, ...sevCount));
    const sevFacet = h("div", { class: "facet" + (state.filters.sev.size ? " has-active" : "") },
      h("div", { class: "facet-head" }, h("h3", {}, "심각도"), h("span", { class: "muted" }, "여럿 고를 수 있음")));
    for (let s = 4; s >= 0; s--) {
      const on = state.filters.sev.has(s);
      sevFacet.append(h("button", {
        type: "button", class: "bar-row", "aria-pressed": String(on),
        onclick: () => { on ? state.filters.sev.delete(s) : state.filters.sev.add(s); applyFilters(); },
      },
      h("span", { class: "lab" }, SEV_LABEL[s]),
      h("span", { class: "track" }, h("span", { class: "fill", style: `display:block;width:${(Math.sqrt(sevCount[s]) / max) * 100}%;background:${sevVar(s)}` })),
      h("span", { class: "count" }, String(sevCount[s]))));
    }
    box.append(sevFacet);

    box.append(toggleFacet("범위", "scope", [["run", "실행용", nodes.filter((n) => !n.dev).length], ["dev", "개발용", nodes.filter((n) => n.dev).length]]));
    box.append(toggleFacet("의존 방식", "kind", [["direct", "직접", nodes.filter((n) => n.kind === "direct").length], ["transitive", "간접", nodes.filter((n) => n.kind === "transitive").length]]));

    const checks = h("div", { class: "facet" }, h("div", { class: "facet-head" }, h("h3", {}, "조건")));
    checks.append(checkRow("newOnly", "새 공지만", nodes.filter((n) => n.new).length));
    checks.append(checkRow("importOnly", "코드에서 import 하는 것만", nodes.filter((n) => n.imports > 0).length));
    box.append(checks);

    // 영향 패키지 목록
    const hit = nodes.filter((n) => n.findings > 0).sort((a, b) => b.severity - a.severity || b.findings - a.findings || a.name.localeCompare(b.name));
    const list = h("div", { class: "facet" }, h("div", { class: "facet-head" }, h("h3", {}, "공지가 있는 패키지"), h("span", { class: "muted num" }, String(hit.length))));
    if (!hit.length) list.append(h("p", { class: "muted" }, "이 그래프에는 공지가 있는 패키지가 없다."));
    const ul = h("ul", { class: "pkg-list" });
    for (const n of hit) {
      ul.append(h("li", {}, h("button", {
        type: "button", "aria-current": String(n.name === state.pkg), title: `${n.name} ${n.version}`,
        onclick: () => selectPackage(n.name),
      },
      h("i", { class: "dot", style: `background:${sevVar(n.severity)}${n.new ? ";box-shadow:0 0 0 2px var(--new)" : ""}` }),
      h("span", { class: "name" }, n.name),
      h("span", { class: "meta" }, `${n.findings}건`))));
    }
    list.append(ul);
    box.append(list);
  }

  function toggleFacet(title, key, opts) {
    const wrap = h("div", { class: "facet" }, h("div", { class: "facet-head" }, h("h3", {}, title)));
    const row = h("div", { class: "toggles" });
    for (const [val, label, count] of opts) {
      const on = state.filters[key] === val;
      row.append(h("button", {
        type: "button", class: "toggle", "aria-pressed": String(on),
        onclick: () => { state.filters[key] = on ? null : val; applyFilters(); },
      }, label, h("span", { class: "count" }, String(count))));
    }
    wrap.append(row);
    return wrap;
  }

  function checkRow(key, label, count) {
    const input = h("input", { type: "checkbox", onchange: (e) => { state.filters[key] = e.target.checked; applyFilters(); } });
    input.checked = state.filters[key];
    return h("label", { class: "check" }, input, h("span", {}, label), h("span", { class: "count" }, String(count)));
  }

  $("clear-filters").addEventListener("click", () => {
    state.filters = { sev: new Set(), scope: null, kind: null, newOnly: false, importOnly: false };
    applyFilters();
  });

  // ---------- 속성 ----------
  let pkgToken = 0;
  let lastPkg = null; // 마지막으로 받은 /api/package 응답

  function selectPackage(name, opts = {}) {
    state.pkg = name || null;
    writeHash();
    if (graph && !opts.fromGraph) {
      const n = name && state.data.nodes.find((x) => x.name === name);
      graph.select(n ? n.id : null);
    }
    // 주변 보기에서 지금 그래프에 없는 패키지를 고르면 그 패키지를 중심으로 다시 그린다.
    if (name && state.mode === "focus" && !state.data.nodes.some((x) => x.name === name)) {
      state.focus = name;
      loadGraph();
    }
    renderFacets();
    loadInspector();
  }

  async function loadInspector() {
    const box = $("inspector");
    const name = state.pkg;
    const token = ++pkgToken;
    if (!name) {
      lastPkg = null;
      box.replaceChildren(h("p", { class: "muted" }, "그래프에서 점을 누르거나 Ctrl K 로 패키지를 찾으면 여기에 속성이 나온다."));
      return;
    }
    box.replaceChildren(h("p", { class: "loading" }, `${name} 속성을 불러오는 중`));
    try {
      const data = await api(`/api/package/${encodeURIComponent(name)}`);
      if (token !== pkgToken) return;
      lastPkg = data;
      renderInspector(data);
    } catch (e) {
      if (token !== pkgToken) return;
      lastPkg = null;
      box.replaceChildren(e.status === 404
        ? h("p", { class: "muted" }, `${name} 는 어느 프로젝트에도 없다.`)
        : errorBox(`${name} 속성을 불러오지 못했다`, e, loadInspector));
    }
  }

  function relList(items, emptyText) {
    if (!items.length) return h("p", { class: "muted" }, emptyText);
    const LIMIT = 12;
    const ul = h("ul", { class: "rel-list" });
    const row = (n) => h("li", {},
      h("i", { class: "dot", style: `background:${sevVar(n.severity || 0)}` }),
      n.kind === "root" ? h("span", { class: "muted" }, "우리 프로젝트") : h("button", { type: "button", onclick: () => selectPackage(n.name) }, n.name),
      h("span", { class: "ver" }, n.version),
      n.marker ? h("span", { class: "cond", title: "설치 조건" }, h("span", { class: "cond-k" }, "조건"), n.marker) : null,
      n.extra ? h("span", { class: "cond", title: "선택 묶음(extra)" }, h("span", { class: "cond-k" }, "extra"), n.extra) : null,
      n.group ? h("span", { class: "cond", title: "의존성 그룹" }, h("span", { class: "cond-k" }, "그룹"), n.group) : null,
      n.linux === false ? h("span", { class: "badge" }, "다른 OS 전용") : null);
    items.slice(0, LIMIT).forEach((n) => ul.append(row(n)));
    const frag = [ul];
    if (items.length > LIMIT) {
      const more = h("button", { type: "button", class: "link-btn more-btn" }, `${items.length - LIMIT}개 더 보기`);
      more.addEventListener("click", () => { items.slice(LIMIT).forEach((n) => ul.append(row(n))); more.remove(); });
      frag.push(more);
    }
    return frag;
  }

  function section(title, count, ...body) {
    return h("section", { class: "sec" }, h("h3", {}, title, count == null ? null : h("span", { class: "count" }, String(count))), ...body);
  }

  function renderInspector(data) {
    const box = $("inspector");
    const u = data.usages.find((x) => x.project === state.project);
    const others = data.usages.filter((x) => x.project !== state.project);
    const out = [];
    if (!u) {
      out.push(h("div", { class: "insp-title" }, h("span", { class: "name" }, data.name)));
      out.push(h("p", { class: "muted" }, "지금 고른 프로젝트에서는 쓰지 않는다."));
    } else {
      const versions = u.versions.map((v) => v.version);
      const top = u.versions.reduce((a, b) => (b.severity > a.severity ? b : a), u.versions[0] || {});
      out.push(h("div", { class: "insp-title" }, h("span", { class: "name" }, data.name), h("span", { class: "ver" }, versions.join(", "))));
      const kind = top.kind === "root" ? "우리 프로젝트" : top.kind === "direct" ? "직접 의존" : "간접 의존";
      out.push(h("div", { class: "insp-sub" }, `${kind}, ${u.label}`));

      const props = h("dl", { class: "props" });
      const prop = (k, ...v) => props.append(h("dt", {}, k), h("dd", {}, ...v));
      prop("범위", u.scope === "runtime" ? "실행용" : u.scope === "dev" ? "개발용" : "리눅스에 설치 안 됨");
      prop("우리 고정", u.constraint
        ? [h("span", { class: "mono" }, u.constraint), u.constraint_group ? h("span", { class: "muted" }, ` (그룹 ${u.constraint_group})`) : null]
        : h("span", { class: "muted" }, "직접 지정 없음"));
      prop("잠금 버전", h("span", { class: "mono" }, versions.join(", ")));
      if (u.installed == null) prop("설치 환경", h("span", { class: "muted" }, "설치돼 있지 않거나 확인할 수 없음"));
      else if (!versions.includes(u.installed)) prop("설치 환경", h("span", { class: "warn" }, h("span", { class: "mono" }, u.installed), " 잠금 버전과 다르다"));
      else prop("설치 환경", h("span", { class: "mono" }, u.installed));
      prop("관계", `부모 ${u.parents.length}, 자식 ${u.children.length}`);
      prop("import", `${u.imports.length}곳`);
      prop("공지", u.findings.length ? `${u.findings.length}건` : "없음");
      out.push(props);

      out.push(h("div", { class: "insp-actions" },
        h("button", { type: "button", class: "btn", onclick: () => expandAround(data.name) }, "이웃 펼치기"),
        h("button", { type: "button", class: "btn primary", onclick: () => openPlan(data, u) }, "묶음 계산 ▶")));

      out.push(section("이 패키지를 요구하는 것", u.parents.length, relList(u.parents, "요구하는 패키지가 없다.")));
      out.push(section("이 패키지가 요구하는 것", u.children.length, relList(u.children, "요구하는 패키지가 없다.")));
      out.push(section("코드에서 import 하는 곳", u.imports.length, u.imports.length
        ? h("ul", { class: "imports" }, u.imports.map((i) => h("li", { title: `import ${i.module}` }, i.path, h("span", { class: "ln" }, `:${i.line}`))))
        : h("p", { class: "muted" }, "우리 코드에서 직접 import 하지 않는다.")));
      if (u.findings.length) {
        const fs = [...u.findings].sort((a, b) => sevRank(b.severity) - sevRank(a.severity) || String(b.modified).localeCompare(String(a.modified)));
        const LIMIT = 5;
        const wrap = h("div", {}, fs.slice(0, LIMIT).map(findingEl));
        const more = fs.length > LIMIT ? h("button", { type: "button", class: "link-btn more-btn" }, `${fs.length - LIMIT}건 더 보기`) : null;
        if (more) more.addEventListener("click", () => { wrap.append(...fs.slice(LIMIT).map(findingEl)); more.remove(); });
        out.push(section("공지", u.findings.length,
          u.unfixed ? h("p", { class: "muted", style: "margin:0 0 4px" }, `수정 버전이 없는 공지 ${u.unfixed}건`) : null, wrap, more));
      } else {
        out.push(section("공지", 0, h("p", { class: "muted" }, "이 버전에 알려진 공지가 없다.")));
      }
    }
    if (others.length) {
      out.push(section("다른 프로젝트에서도 사용", others.length, h("ul", { class: "other-proj" }, others.map((o) => h("li", {},
        h("button", { type: "button", onclick: () => switchProject(o.project) }, o.label),
        h("span", { class: "mono muted" }, o.versions.map((v) => v.version).join(", ")))))));
    }
    box.replaceChildren(...out.flat());
  }

  function findingEl(f) {
    const r = sevRank(f.severity);
    const [primary, ...aliases] = f.ids || [];
    return h("div", { class: "finding" },
      h("div", { class: "finding-head" },
        h("span", { class: "badge sev", style: `background:${sevVar(r)}`, title: f.severity || "등급 미상" }, f.severity ? SEV_LABEL[r] : "등급 미상"),
        primary ? h("a", { href: `https://osv.dev/vulnerability/${encodeURIComponent(primary)}`, target: "_blank", rel: "noopener" }, primary) : null,
        aliases.length ? h("span", { class: "alias" }, aliases.join(" ")) : null,
        f.new ? h("span", { class: "badge new" }, "새 공지") : null,
        f.malicious ? h("span", { class: "badge mal" }, "악성 패키지") : null),
      f.summary ? h("p", {}, f.summary) : null,
      f.fixed
        ? h("div", { class: "fix" }, "수정 버전 ", h("span", { class: "mono" }, f.fixed), f.version ? h("span", { class: "muted" }, `  (지금 ${f.version})`) : null)
        : h("div", { class: "fix none" }, "수정 버전 없음"));
  }

  // ---------- 묶음 계산 ----------
  const planDlg = $("plan-dialog");
  let planRunning = false;
  let planCtx = null;

  function suggestTarget(data, u) {
    if (u.suggested_target !== undefined) return u.suggested_target || "";
    // suggested_target 이 아직 없는 서버: 공지의 수정 버전 중 가장 높은 것
    const fixed = u.findings.map((f) => f.fixed).filter(Boolean);
    if (!fixed.length) return "";
    const cmp = (a, b) => {
      const pa = a.split(/[.+-]/), pb = b.split(/[.+-]/);
      for (let i = 0; i < Math.max(pa.length, pb.length); i++) {
        const x = parseInt(pa[i], 10) || 0, y = parseInt(pb[i], 10) || 0;
        if (x !== y) return x - y;
      }
      return 0;
    };
    return `${data.name}>=${fixed.sort(cmp).pop()}`;
  }

  function openPlan(data, u) {
    planCtx = { project: state.project, name: data.name };
    if (!planRunning) {
      $("plan-targets").value = suggestTarget(data, u);
      $("plan-targets").placeholder = `예: ${data.name}>=버전`;
      $("plan-result").replaceChildren();
      $("plan-status").textContent = "";
    }
    $("plan-title").textContent = `묶음 계산, ${currentProject() ? currentProject().label : state.project}`;
    planDlg.showModal();
    $("plan-targets").focus();
  }

  async function runPlan() {
    if (planRunning) return;
    const targets = $("plan-targets").value.split("\n").map((s) => s.trim()).filter(Boolean);
    const status = $("plan-status");
    if (!targets.length) { status.textContent = "올릴 목표를 한 줄 이상 적는다."; return; }
    const date = $("plan-date").value || null;
    const btn = $("plan-run");
    planRunning = true;
    btn.disabled = true;
    btn.classList.add("busy");
    btn.textContent = "계산 중";
    status.textContent = "uv 로 잠금 파일을 다시 풀고 있다. 1-20초 걸린다.";
    $("plan-result").replaceChildren();
    const t0 = performance.now();
    const tick = setInterval(() => { status.textContent = `uv 로 잠금 파일을 다시 풀고 있다. ${((performance.now() - t0) / 1000).toFixed(0)}초 지남`; }, 1000);
    try {
      const r = await api("/api/plan", {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ project: planCtx.project, targets, exclude_newer: date }),
      });
      status.textContent = "";
      renderPlan(r);
    } catch (e) {
      status.textContent = "";
      $("plan-result").replaceChildren(errorBox(e.status === 422 ? "목표 조건을 읽을 수 없다" : "묶음 계산을 하지 못했다", e, runPlan));
    } finally {
      clearInterval(tick);
      planRunning = false;
      btn.disabled = false;
      btn.classList.remove("busy");
      btn.textContent = "계산";
    }
  }

  function renderPlan(r) {
    const box = $("plan-result");
    const out = [];
    const changed = Object.entries(r.diff?.changed || {});
    const added = Object.entries(r.diff?.added || {});
    const removed = Object.entries(r.diff?.removed || {});
    out.push(h("div", { class: "headline " + (r.ok ? "ok" : "fail") },
      r.ok ? "풀린다" : r.error ? "계산하지 못했다" : "풀리지 않는다",
      h("span", { class: "muted" }, `${Number(r.seconds || 0).toFixed(1)}초, 기준 ${r.commit || ""}${r.exclude_newer ? `, ${r.exclude_newer} 까지 나온 버전만` : ""}`)));

    if (r.ok) {
      out.push(h("div", {}, h("h3", {}, "함께 올려야 하는 고정"),
        r.relaxed?.length
          ? h("p", { class: "muted", style: "margin:0 0 6px" }, "우리 pyproject 에서 고정을 풀어야 풀린 패키지다.")
          : h("p", { class: "muted", style: "margin:0" }, "다른 고정은 풀지 않아도 된다."),
        r.relaxed?.length ? h("div", { class: "relaxed" }, r.relaxed.map((n) => h("span", { class: "cond" }, n))) : null));
      const rows = [
        ...changed.map(([n, [a, b]]) => h("tr", {}, h("td", {}, n), h("td", {}, a), h("td", { class: "to" }, b))),
        ...added.map(([n, v]) => h("tr", {}, h("td", {}, n), h("td", { class: "ko" }, "새로 들어옴"), h("td", { class: "to" }, v))),
        ...removed.map(([n, v]) => h("tr", {}, h("td", {}, n), h("td", {}, v), h("td", { class: "ko" }, "빠짐"))),
      ];
      out.push(h("div", {}, h("h3", {}, `바뀌는 패키지 ${rows.length}개`),
        rows.length
          ? h("table", { class: "chg" }, h("thead", {}, h("tr", {}, h("th", {}, "패키지"), h("th", {}, "지금"), h("th", {}, "바뀐 뒤"))), h("tbody", {}, rows))
          : h("p", { class: "muted", style: "margin:0" }, "잠금 파일이 바뀌지 않는다.")));
    } else if (r.error) {
      out.push(h("p", { class: "err-line", role: "alert" }, r.error));
      if (r.message) out.push(h("details", { class: "raw" }, h("summary", {}, "uv 오류 원문"), h("pre", {}, r.message)));
    } else {
      out.push(h("div", {}, h("h3", {}, "막는 조건"),
        r.blockers?.length
          ? h("ul", {}, r.blockers.map(([who, req]) => h("li", { class: "blocker" }, h("span", { class: "mono" }, who), " 가 ", h("span", { class: "mono" }, req), " 를 요구")))
          : h("p", { class: "muted", style: "margin:0" }, "막는 조건을 원문에서 뽑지 못했다. 아래 원문을 본다.")));
      if (r.message) out.push(h("details", { class: "raw" }, h("summary", {}, "uv 오류 원문"), h("pre", {}, r.message)));
    }

    const imps = Object.entries(r.imports || {});
    if (imps.length) {
      out.push(h("div", {}, h("h3", {}, "바뀌는 패키지를 import 하는 코드"),
        imps.map(([n, list]) => h("div", { style: "margin-bottom:6px" },
          h("div", { class: "mono", style: "font-size:12px;color:var(--fg-0)" }, n),
          h("ul", { class: "imports", style: "padding-left:12px" }, list.map((i) => h("li", {}, i.path, h("span", { class: "ln" }, `:${i.line}`))))))));
    }
    box.replaceChildren(...out);

    if (r.ok && planCtx.project === state.project) {
      const names = new Set([...changed.map(([n]) => n), ...added.map(([n]) => n)]);
      const ids = new Set(state.data.nodes.filter((n) => names.has(n.name)).map((n) => n.id));
      setHighlight(ids.size ? ids : null);
    }
  }

  function setHighlight(ids) {
    state.highlight = ids;
    if (graph) graph.setHighlight(ids);
    $("clear-highlight").hidden = !ids;
  }

  $("plan-run").addEventListener("click", runPlan);
  $("clear-highlight").addEventListener("click", () => setHighlight(null));
  $("plan-targets").addEventListener("keydown", (e) => { if (e.key === "Enter" && (e.ctrlKey || e.metaKey)) runPlan(); });

  // ---------- 아래 시간 막대 ----------
  const tl = { months: [], bins: [], dragging: null };
  const monthKey = (iso) => String(iso || "").slice(0, 7);

  let findingsToken = 0;
  async function loadFindings() {
    const token = ++findingsToken;
    const chart = $("tl-chart");
    chart.replaceChildren(h("p", { class: "loading" }, "공지를 불러오는 중"));
    clearRange(true);
    try {
      let list;
      try {
        list = await api(`/api/findings/${encodeURIComponent(state.project)}`);
      } catch (e) {
        if (e.status !== 404) throw e;
        list = await findingsFallback();
      }
      if (token !== findingsToken) return;
      state.findings = list.map((f) => ({ ...f, rank: f.severity_rank ?? sevRank(f.severity) }));
      renderTimeline();
      recomputeRangeIds();
    } catch (e) {
      if (token !== findingsToken) return;
      chart.replaceChildren(errorBox("공지 목록을 불러오지 못했다", e, loadFindings));
      $("tl-info").textContent = "";
    }
  }

  // /api/findings 가 없는 서버: 영향 패키지마다 /api/package 로 모은다.
  async function findingsFallback() {
    const vul = await api("/api/vulnerable");
    const names = vul.filter((r) => r.projects.some((p) => p.project === state.project)).map((r) => r.name);
    const pkgs = await Promise.all(names.map((n) => api(`/api/package/${encodeURIComponent(n)}`).catch(() => null)));
    const out = [];
    for (const p of pkgs) {
      const u = p && p.usages.find((x) => x.project === state.project);
      if (u) u.findings.forEach((f) => out.push({ name: p.name, ...f }));
    }
    return out.sort((a, b) => String(b.modified).localeCompare(String(a.modified)));
  }

  function renderTimeline() {
    const chart = $("tl-chart");
    const fs = state.findings.filter((f) => f.modified);
    if (!fs.length) {
      chart.replaceChildren(h("p", { class: "muted" }, "이 프로젝트에는 공지가 없다."));
      $("tl-info").textContent = "공지 0건";
      tl.months = [];
      tl.brush = null;
      return;
    }
    const keys = fs.map((f) => monthKey(f.modified)).sort();
    const [y0, m0] = keys[0].split("-").map(Number);
    const [y1, m1] = keys[keys.length - 1].split("-").map(Number);
    const months = [];
    for (let y = y0, m = m0; y < y1 || (y === y1 && m <= m1); m === 12 ? (y++, m = 1) : m++) months.push(`${y}-${String(m).padStart(2, "0")}`);
    const idx = new Map(months.map((k, i) => [k, i]));
    const bins = months.map(() => [0, 0, 0, 0, 0]);
    fs.forEach((f) => { bins[idx.get(monthKey(f.modified))][f.rank]++; });
    tl.months = months;
    tl.bins = bins;
    tl.idx = idx;
    drawTimeline();
  }

  function drawTimeline() {
    const chart = $("tl-chart");
    if (!tl.months.length) return;
    const W = Math.max(200, chart.clientWidth - 24);
    const H = Math.max(60, chart.clientHeight - 8);
    const padB = 18, padT = 4;
    const n = tl.months.length;
    const bw = W / n;
    const max = Math.max(1, ...tl.bins.map((b) => b.reduce((a, c) => a + c, 0)));
    const NS = "http://www.w3.org/2000/svg";
    const s = (tag, attrs) => { const el = document.createElementNS(NS, tag); for (const k in attrs) el.setAttribute(k, attrs[k]); return el; };
    const svg = s("svg", { viewBox: `0 0 ${W} ${H}`, preserveAspectRatio: "none", tabindex: "0", role: "img",
      "aria-label": `공지 수정일 월별 막대, ${tl.months[0]}부터 ${tl.months[n - 1]}까지. 끌어서 구간을 고른다. Esc 로 구간을 지운다.` });
    const plotH = H - padB - padT;
    tl.groups = tl.bins.map((b, i) => {
      let y = H - padB;
      const g = s("g", {});
      for (let r = 1; r <= 4; r++) {
        if (!b[r]) continue;
        const hh = (b[r] / max) * plotH;
        y -= hh;
        g.append(s("rect", { x: i * bw + Math.min(1, bw * 0.15), y, width: Math.max(1, bw - Math.min(2, bw * 0.3)), height: hh, fill: `var(--sev-${r})` }));
      }
      const t = s("title", {});
      t.textContent = `${tl.months[i]}: ${b.reduce((a, c) => a + c, 0)}건`;
      g.append(t);
      svg.append(g);
      return g;
    });
    const axis = s("g", { class: "axis" });
    axis.append(s("line", { x1: 0, x2: W, y1: H - padB + 0.5, y2: H - padB + 0.5 }));
    // 눈금: 해가 바뀌는 달과 첫 달, 기간이 짧으면 몇 달 간격도
    const step = Math.max(1, Math.ceil(n / Math.max(1, Math.floor(W / 64))));
    tl.months.forEach((k, i) => {
      const isJan = k.endsWith("-01");
      if (!(i === 0 || isJan || (n <= 36 && i % step === 0))) return;
      const t = s("text", { x: i * bw + 2, y: H - 4 });
      t.textContent = i === 0 || isJan ? k.replace("-", ".") : k.slice(5);
      axis.append(t);
      axis.append(s("line", { x1: i * bw + 0.5, x2: i * bw + 0.5, y1: H - padB, y2: H - padB + 4 }));
    });
    svg.append(axis);
    tl.brush = s("rect", { class: "brush", y: padT - 2, height: plotH + 2 });
    svg.append(tl.brush);
    tl.bw = bw;
    tl.W = W;
    svg.addEventListener("pointerdown", onBrushStart);
    svg.addEventListener("keydown", (e) => { if (e.key === "Escape") clearRange(); });
    chart.replaceChildren(svg);
    updateBrush();
  }

  // 구간 표시만 바꾼다(끄는 동안 svg 를 다시 만들지 않는다)
  function updateBrush() {
    if (!tl.brush) return;
    const r = state.range;
    tl.groups.forEach((g, i) => g.classList.toggle("dim", !!r && (i < r[0] || i > r[1])));
    tl.brush.style.display = r ? "" : "none";
    if (r) { tl.brush.setAttribute("x", r[0] * tl.bw); tl.brush.setAttribute("width", (r[1] - r[0] + 1) * tl.bw); }
    renderTlInfo();
  }

  function monthAt(svg, clientX) {
    const r = svg.getBoundingClientRect();
    const x = ((clientX - r.left) / r.width) * tl.W;
    return Math.min(tl.months.length - 1, Math.max(0, Math.floor(x / tl.bw)));
  }

  function onBrushStart(e) {
    if (e.button !== 0) return;
    e.preventDefault(); // 마우스로 끌 때는 포커스 테두리를 띄우지 않는다
    const svg = e.currentTarget;
    svg.setPointerCapture(e.pointerId);
    const start = monthAt(svg, e.clientX);
    const startX = e.clientX;
    const prev = state.range;
    let moved = false;
    const move = (ev) => {
      if (!moved && Math.abs(ev.clientX - startX) < 4) return;
      moved = true;
      const cur = monthAt(svg, ev.clientX);
      state.range = [Math.min(start, cur), Math.max(start, cur)];
      updateBrush();
    };
    const up = () => {
      svg.removeEventListener("pointermove", move);
      svg.removeEventListener("pointerup", up);
      svg.removeEventListener("pointercancel", up);
      if (moved) { recomputeRangeIds(); applyFilters(); return; }
      // 끌지 않고 누르기: 구간 밖이면 구간을 지운다
      if (prev && (start < prev[0] || start > prev[1])) clearRange();
    };
    svg.addEventListener("pointermove", move);
    svg.addEventListener("pointerup", up);
    svg.addEventListener("pointercancel", up);
  }

  function recomputeRangeIds() {
    if (!state.range || !tl.months.length) { state.rangeIds = null; return; }
    const [a, b] = state.range;
    const ka = tl.months[a], kb = tl.months[b];
    state.rangeIds = new Set(state.findings.filter((f) => { const k = monthKey(f.modified); return k >= ka && k <= kb; })
      .map((f) => `${f.name}@${f.version}`));
  }

  function clearRange(silent) {
    if (!state.range && !silent) return;
    state.range = null;
    state.rangeIds = null;
    if (!silent) { updateBrush(); applyFilters(); }
  }

  function renderTlInfo() {
    const el = $("tl-info");
    el.replaceChildren();
    $("tl-clear").hidden = !state.range;
    if (!state.range) {
      el.append(`전체 `, h("b", { class: "num" }, String(state.findings.length)), "건. 막대 위를 끌어 구간을 고르면 그 구간에 수정된 공지가 있는 패키지만 남는다.");
      return;
    }
    const [a, b] = state.range;
    const ka = tl.months[a], kb = tl.months[b];
    const inR = state.findings.filter((f) => { const k = monthKey(f.modified); return k >= ka && k <= kb; });
    const pk = new Set(inR.map((f) => f.name));
    el.append(h("span", { class: "num" }, a === b ? ka : `${ka} – ${kb}`), h("br"), "공지 ", h("b", { class: "num" }, String(inR.length)), "건, 패키지 ", h("b", { class: "num" }, String(pk.size)), "개");
  }

  $("tl-clear").addEventListener("click", () => clearRange());
  if ("ResizeObserver" in window) {
    let rt = 0;
    new ResizeObserver(() => { cancelAnimationFrame(rt); rt = requestAnimationFrame(drawTimeline); }).observe($("tl-chart"));
  }

  // ---------- 검색 창 ----------
  const pal = $("palette");
  const palInput = $("palette-input");
  const palList = $("palette-list");
  let palItems = [];
  let palIdx = 0;
  let palTimer = 0;
  let palToken = 0;
  let palReturn = null;

  function openPalette() {
    palReturn = document.activeElement;
    pal.hidden = false;
    palInput.value = "";
    palItems = [];
    renderPalette("이름 일부를 입력한다.");
    palInput.focus();
  }
  function closePalette() {
    pal.hidden = true;
    if (palReturn && palReturn.focus) palReturn.focus();
  }

  function renderPalette(emptyText) {
    palList.replaceChildren();
    if (!palItems.length) {
      palList.append(h("li", { class: "empty", role: "option", "aria-disabled": "true" }, emptyText));
      palInput.removeAttribute("aria-activedescendant");
      return;
    }
    const label = (id) => (state.projects.find((p) => p.id === id) || { label: id }).label;
    palItems.forEach((it, i) => {
      palList.append(h("li", {
        id: `pal-${i}`, role: "option", "aria-selected": String(i === palIdx),
        onmousedown: (e) => { e.preventDefault(); choosePalette(i); },
        onmousemove: () => { if (palIdx !== i) { palIdx = i; markPalette(); } },
      },
      h("i", { class: "dot", style: `background:${sevVar(it.severity)}`, title: SEV_LABEL[it.severity] }),
      h("span", { class: "name" }, it.name),
      h("span", { class: "projs" }, it.projects.map(label).join(", "))));
    });
    markPalette();
  }
  function markPalette() {
    [...palList.children].forEach((li, i) => li.setAttribute("aria-selected", String(i === palIdx)));
    palInput.setAttribute("aria-activedescendant", `pal-${palIdx}`);
    const cur = palList.children[palIdx];
    if (cur) cur.scrollIntoView({ block: "nearest" });
  }
  function choosePalette(i) {
    const it = palItems[i];
    if (!it) return;
    closePalette();
    if (!it.projects.includes(state.project) && it.projects.length) switchProject(it.projects[0], it.name);
    else selectPackage(it.name);
  }

  palInput.addEventListener("input", () => {
    clearTimeout(palTimer);
    const q = palInput.value.trim();
    if (!q) { palItems = []; renderPalette("이름 일부를 입력한다."); return; }
    palTimer = setTimeout(async () => {
      const token = ++palToken;
      try {
        const res = await api(`/api/search?q=${encodeURIComponent(q)}`);
        if (token !== palToken) return;
        palItems = res;
        palIdx = 0;
        renderPalette(`'${q}' 와 맞는 패키지가 없다.`);
      } catch (e) {
        if (token !== palToken) return;
        palItems = [];
        renderPalette(`검색하지 못했다: ${e.message}`);
      }
    }, 160);
  });
  palInput.addEventListener("keydown", (e) => {
    if (e.key === "ArrowDown") { e.preventDefault(); if (palItems.length) { palIdx = (palIdx + 1) % palItems.length; markPalette(); } }
    else if (e.key === "ArrowUp") { e.preventDefault(); if (palItems.length) { palIdx = (palIdx - 1 + palItems.length) % palItems.length; markPalette(); } }
    else if (e.key === "Enter") { e.preventDefault(); choosePalette(palIdx); }
    else if (e.key === "Escape") { e.preventDefault(); closePalette(); }
    else if (e.key === "Tab") { e.preventDefault(); }
  });
  pal.addEventListener("mousedown", (e) => { if (e.target === pal) closePalette(); });
  $("open-palette").addEventListener("click", openPalette);
  document.addEventListener("keydown", (e) => {
    if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "k") {
      e.preventDefault();
      if (planDlg.open) return;
      pal.hidden ? openPalette() : closePalette();
    }
  });
  if (/Mac|iPhone|iPad/.test(navigator.platform)) document.querySelectorAll("kbd").forEach((k) => { k.textContent = k.textContent.replace("Ctrl", "⌘"); });

  // ---------- 머리 줄 ----------
  const sel = $("project-select");

  function renderProjects() {
    sel.replaceChildren(...state.projects.map((p) => h("option", { value: p.id }, p.label)));
    sel.disabled = !state.projects.length;
    sel.value = state.project;
    renderProjectMeta();
  }

  function renderProjectMeta() {
    const p = currentProject();
    const el = $("project-meta");
    el.replaceChildren();
    if (!p) return;
    el.append(...[
      h("span", { class: "mono", title: `기준 ${p.ref}` }, p.commit),
      h("span", {}, "패키지 ", h("b", { class: "num" }, String(p.packages))),
      h("span", { class: p.vulnerable ? "bad" : "" }, "공지 있는 패키지 ", h("b", { class: "num" }, String(p.vulnerable))),
      h("span", { class: p.new_findings ? "fresh" : "" }, "새 공지 ", h("b", { class: "num" }, String(p.new_findings))),
      p.mismatched?.length ? h("span", { class: "opt", title: p.mismatched.join(", ") }, "설치 버전 차이 ", h("b", { class: "num" }, String(p.mismatched.length))) : null,
      p.baseline ? h("span", { class: "badge base", title: "처음 읽은 실행이라 새 공지를 비교할 이전 기록이 없다" }, "기준선") : null,
    ].filter(Boolean));
  }

  async function loadStatus() {
    const el = $("osv-date");
    try {
      const s = await api("/api/status");
      const o = s.osv || {};
      const d = (o.latest || o.modified) ? String(o.latest || o.modified).slice(0, 10) : null;
      el.textContent = (d ? `공지 자료 ${d}` : "공지 자료 날짜 모름") +
        (o.stale && o.age_days != null ? ` · ${o.age_days}일 지남` : "") + (o.last_error ? " · 받기 실패" : "");
      el.title = [s.refreshed_at && `마지막으로 읽은 시각 ${s.refreshed_at}`, o.last_error].filter(Boolean).join("\n");
    } catch (e) {
      el.textContent = "공지 자료 날짜 확인 못함";
      el.title = e.message;
    }
  }

  async function loadOverview() {
    setStageMsg(h("span", { class: "loading" }, "프로젝트 목록을 불러오는 중"));
    try {
      const o = await api("/api/overview");
      state.projects = o.projects || [];
    } catch (e) {
      setStageMsg(errorBox("프로젝트 목록을 불러오지 못했다", e, loadOverview));
      return;
    }
    if (!state.projects.length) {
      setStageMsg([h("strong", {}, "읽을 프로젝트가 없다"), h("span", {}, "projects.toml 에 프로젝트를 적은 뒤 새로고침한다.")]);
      return;
    }
    if (!currentProject()) state.project = state.projects[0].id;
    renderProjects();
    writeHash();
    loadAll();
  }

  function loadAll() {
    loadGraph();
    loadFindings();
    loadInspector();
  }

  function switchProject(id, pkg) {
    if (id === state.project && pkg === undefined) return;
    state.project = id;
    sel.value = id;
    if (pkg !== undefined) { state.pkg = pkg; state.focus = pkg; }
    setHighlight(null);
    renderProjectMeta();
    writeHash();
    loadAll();
  }
  sel.addEventListener("change", () => switchProject(sel.value));

  $("refresh").addEventListener("click", async () => {
    const btn = $("refresh");
    btn.disabled = true;
    btn.classList.add("busy");
    btn.textContent = "다시 읽는 중";
    try {
      const o = await api("/api/refresh", { method: "POST" });
      state.projects = o.projects || [];
      if (!currentProject() && state.projects.length) state.project = state.projects[0].id;
      renderProjects();
      loadStatus();
      loadAll();
    } catch (e) {
      setStageMsg(errorBox("다시 읽지 못했다", e, () => $("refresh").click()));
    } finally {
      btn.disabled = false;
      btn.classList.remove("busy");
      btn.textContent = "새로고침";
    }
  });

  document.querySelectorAll("[data-mode]").forEach((b) => b.addEventListener("click", () => setMode(b.dataset.mode)));
  document.querySelectorAll("[data-depth]").forEach((b) => b.addEventListener("click", () => setDepth(+b.dataset.depth)));
  $("fit").addEventListener("click", () => graph && graph.fit());

  // ---------- 시작 ----------
  document.querySelectorAll("[data-mode]").forEach((b) => b.setAttribute("aria-pressed", String(b.dataset.mode === state.mode)));
  document.querySelectorAll("[data-depth]").forEach((b) => {
    b.setAttribute("aria-pressed", String(+b.dataset.depth === state.depth));
    b.disabled = state.mode !== "focus";
  });
  initGraph();
  loadStatus();
  loadOverview();
})();
