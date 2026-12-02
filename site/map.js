/* 서비스 지도. app.js 다음에 읽혀 ROUTES.map 을 덮어쓴다.
   app.js 의 공용 함수(api, esc, crumb, view, gen, loadingHtml, errorHtml, emptyHtml, stateHtml, fmtMs, fmtInt, fmtPct,
   svcLabel, RULES, LF, onResize)를 그대로 쓴다. 데이터는 /api/service-map 응답. */
'use strict';
(() => {
  const MAP_RANGES = [['1h', '1시간', 3600], ['24h', '24시간', 86400], ['7d', '7일', 7 * 86400]];
  const MS = {range: '24h', tests: false, sel: null};
  // 시험용으로 띄운 서비스. 이 서비스에서만 불린 대상(가짜 모델 등)도 시험용으로 본다
  const TEST_RE = /-test$|selftest|^unknown_service(:|$)/i;
  const NAME = {
    aichatter: 'AI 서버', 'demo-spring': '웹 서버', 'demo-spring-test': '웹 서버', 'demo-front': '브라우저',
    vllm: '사내 LLM', elasticsearch: 'Elasticsearch', 'file-server': '파일 서버', database: 'DB',
    'web-search': '웹 검색', 'web-page': '웹 페이지 읽기', openai: 'OpenAI', anthropic: 'Anthropic', google: 'Google Gemini',
    gemini: 'Google Gemini', llm: 'LLM(제공자 기록 없음)', 'tracer-selftest': 'Tracer 자체 점검',
  };
  const KIND_TEXT = {llm: 'LLM', es: '검색 저장소', file: '파일 저장소', db: 'DB', search: '웹 검색 도구', url: '웹 페이지 읽기 도구'};
  // 문제: 에러율 5% 이상, 주의: 에러율 1% 이상 또는 느린 원인이 잡힌 요청 20% 이상
  const status = n => ((n.error_ratio || 0) >= 0.05 ? 'bad' : (n.error_ratio || 0) >= 0.01 || (n.cause_ratio || 0) >= 0.2 ? 'warn' : '');
  const ST_TEXT = {bad: '문제', warn: '주의'};
  const p2 = n => String(n).padStart(2, '0');
  const when = us => { const d = new Date(us / 1000), t = `${p2(d.getHours())}:${p2(d.getMinutes())}`; return new Date().toDateString() === d.toDateString() ? `오늘 ${t}` : `${p2(d.getMonth() + 1)}-${p2(d.getDate())} ${t}`; };

  /* ---------- 아이콘(24 격자, 선 굵기 1.7) ---------- */
  const P = {
    browser: '<rect x="3" y="4.5" width="18" height="15" rx="2"/><path d="M3 8.5h18"/><circle cx="6" cy="6.5" r=".4"/><circle cx="8.2" cy="6.5" r=".4"/>',
    web: '<rect x="4" y="4" width="16" height="6.5" rx="1.5"/><rect x="4" y="13.5" width="16" height="6.5" rx="1.5"/><path d="M7.5 7.2h.01M7.5 16.7h.01M11 7.2h5M11 16.7h5"/>',
    ai: '<rect x="6" y="6" width="12" height="12" rx="2.2"/><path d="M9.5 3v3M14.5 3v3M9.5 18v3M14.5 18v3M3 9.5h3M3 14.5h3M18 9.5h3M18 14.5h3"/><path d="M12 9.2l.9 1.9 1.9.9-1.9.9-.9 1.9-.9-1.9-1.9-.9 1.9-.9z"/>',
    llm: '<path d="M12 3.5l1.9 4.6 4.6 1.9-4.6 1.9-1.9 4.6-1.9-4.6-4.6-1.9 4.6-1.9z"/><path d="M18.5 15.5l.8 1.9 1.9.8-1.9.8-.8 1.9-.8-1.9-1.9-.8 1.9-.8z"/>',
    es: '<path d="M7 3.5h7l4 4v13H7z"/><path d="M14 3.5v4h4"/><circle cx="11.5" cy="13.5" r="2.6"/><path d="M13.4 15.4l2.4 2.4"/>',
    file: '<path d="M3.5 7a2 2 0 012-2h4l2 2.2h7a2 2 0 012 2V17a2 2 0 01-2 2h-13a2 2 0 01-2-2z"/>',
    db: '<ellipse cx="12" cy="6" rx="7" ry="2.6"/><path d="M5 6v12c0 1.4 3.1 2.6 7 2.6s7-1.2 7-2.6V6"/><path d="M5 12c0 1.4 3.1 2.6 7 2.6s7-1.2 7-2.6"/>',
    search: '<circle cx="12" cy="12" r="8.5"/><path d="M3.5 12h17M12 3.5c2.5 2.6 3.6 5.4 3.6 8.5s-1.1 5.9-3.6 8.5c-2.5-2.6-3.6-5.4-3.6-8.5S9.5 6.1 12 3.5z"/>',
    url: '<path d="M6 3.5h8l4 4v13H6z"/><path d="M14 3.5v4h4"/><path d="M9 13.5h6M9 16.5h4"/>',
    svc: '<rect x="4" y="4" width="16" height="16" rx="3"/><path d="M8 12h8"/>',
  };
  const icon = k => `<svg class="mp-ic" viewBox="0 0 24 24" aria-hidden="true">${P[k] || P.svc}</svg>`;
  function kindOf(n) {
    if (n.kind && n.kind !== 'service') return n.kind;
    const s = n.name.toLowerCase();
    if (!n.kind && /vllm|llm|model|모델/.test(s)) return 'llm';
    if (!n.kind && /elastic/.test(s)) return 'es';
    if (!n.kind && /file|파일/.test(s)) return 'file';
    return 'service';
  }
  function iconOf(n) {
    const k = kindOf(n);
    if (k !== 'service') return k;
    if (/front|browser/i.test(n.name)) return 'browser';
    if (/spring|web/i.test(n.name)) return 'web';
    if (/aichatter|ai-server/i.test(n.name)) return 'ai';
    return 'svc';
  }
  function nameOf(n) {
    if (NAME[n.name]) return NAME[n.name];
    const l = svcLabel(n.name).replace(/\(시험용\)$/, '');
    if (l !== n.name) return l;
    if (kindOf(n) === 'llm') return n.external ? `외부 LLM` : '사내 LLM';
    if (/^unknown_service/.test(n.name)) return '이름 없는 서비스';
    return n.name;
  }
  // 한국어 이름과 원래 이름이 다를 때만 원래 이름을 작게 함께 보인다
  const rawOf = n => (nameOf(n) === n.name ? '' : n.name);

  /* ---------- 데이터 정리 ---------- */
  function prepare(d) {
    const all = asList(d && d.nodes).filter(n => n && n.name);
    const byName = new Map(all.map(n => [n.name, n]));
    const edges = asList(d && d.edges).filter(e => byName.has(e.source) && byName.has(e.target) && e.source !== e.target);
    const test = new Set(all.filter(n => TEST_RE.test(n.name)).map(n => n.name));
    for (let changed = true; changed;) {
      changed = false;
      for (const n of all) {
        if (test.has(n.name)) continue;
        const inc = edges.filter(e => e.target === n.name);
        if (inc.length && inc.every(e => test.has(e.source))) { test.add(n.name); changed = true; }
      }
    }
    const shown = all.filter(n => MS.tests || !test.has(n.name));
    const keep = new Set(shown.map(n => n.name));
    return {all, test, nodes: shown, edges: edges.filter(e => keep.has(e.source) && keep.has(e.target)), allEdges: edges};
  }
  // 회사 안 서비스는 왼쪽부터 흐름 순서(되돌아가는 선을 끊은 뒤 가장 긴 경로 깊이)로, 회사 밖 대상은 맨 오른쪽 열로
  function layout(nodes, edges) {
    const inside = nodes.filter(n => !n.external), outside = nodes.filter(n => n.external);
    const ins = new Set(inside.map(n => n.name));
    const out = new Map(inside.map(n => [n.name, []]));
    edges.forEach(e => { if (ins.has(e.source) && ins.has(e.target)) out.get(e.source).push(e.target); });
    const indeg = new Map(inside.map(n => [n.name, 0]));
    edges.forEach(e => { if (ins.has(e.source) && ins.has(e.target)) indeg.set(e.target, indeg.get(e.target) + 1); });
    const roots = inside.filter(n => !indeg.get(n.name)).sort((a, b) => b.calls - a.calls);
    const order = [...roots, ...[...inside].sort((a, b) => b.calls - a.calls)];
    const state = new Map(), forward = [];
    const dfs = v => {
      state.set(v, 1);
      for (const w of out.get(v)) {
        if (state.get(w) === 1) continue; // 되돌아가는 선
        forward.push([v, w]);
        if (!state.has(w)) dfs(w);
      }
      state.set(v, 2);
    };
    order.forEach(n => { if (!state.has(n.name)) dfs(n.name); });
    const depth = new Map(inside.map(n => [n.name, 0]));
    for (let i = 0; i < inside.length; i++) forward.forEach(([a, b]) => depth.set(b, Math.max(depth.get(b), depth.get(a) + 1)));
    const cols = [];
    inside.forEach(n => { const k = depth.get(n.name); (cols[k] = cols[k] || []).push(n); });
    const layers = cols.filter(Boolean);
    if (!layers.length) layers.push([]);
    layers.push(outside);
    // 같은 열 안에서는 부른 쪽 위치의 가중 평균 순으로 놓아 선이 덜 엇갈리게 한다
    const idx = new Map();
    layers[0].sort((a, b) => b.calls - a.calls).forEach((n, i) => idx.set(n.name, i));
    for (let c = 1; c < layers.length; c++) {
      const bary = n => {
        const inc = edges.filter(e => e.target === n.name && idx.has(e.source));
        const w = inc.reduce((s, e) => s + e.calls, 0);
        return w ? inc.reduce((s, e) => s + idx.get(e.source) * e.calls, 0) / w : 1e9;
      };
      layers[c].sort((a, b) => bary(a) - bary(b) || b.calls - a.calls).forEach((n, i) => idx.set(n.name, i));
    }
    return layers;
  }

  /* ---------- 그리기 ---------- */
  const meter = (v, cls, label, tip) => `<span class="mp-mt" title="${esc(tip)}"><i class="${cls}"><i style="width:${Math.min(Math.max(v || 0, 0), 1) * 100}%"></i></i>${esc(label)} <b>${v ? esc(fmtPct(v)) : '0%'}</b></span>`;
  function cardHtml(n, root, test) {
    const st = status(n);
    const raw = rawOf(n);
    return `<button type="button" class="mp-card${st ? ` st-${st}` : ''}${kindOf(n) !== 'service' ? ' virt' : ''}${MS.sel === n.name ? ' sel' : ''}" data-n="${esc(n.name)}" aria-pressed="${MS.sel === n.name}">
      <span class="mp-hd">${icon(iconOf(n))}<span class="mp-nm"><b>${esc(nameOf(n))}</b>${raw ? `<small>${esc(raw)}</small>` : ''}</span>${test.has(n.name) ? '<span class="mp-tt">시험용</span>' : ''}</span>
      <span class="mp-big"><b>${esc(fmtInt(n.calls))}</b>${root ? '요청 시작' : '호출'}${st ? `<span class="mp-st" title="에러율 5% 이상: 문제, 에러율 1% 이상 또는 느린 원인 20% 이상: 주의">${esc(ST_TEXT[st])}</span>` : ''}</span>
      <span class="mp-lat"><span>평균 <b>${esc(fmtMs(n.avg_ms))}</b></span><span title="호출 10번 중 1번은 이보다 오래 걸림">p90 <b>${esc(fmtMs(n.p90_ms))}</b></span></span>
      <span class="mp-mts">${meter(n.cause_ratio, 'c', '느린 원인', '이 서비스를 거친 요청 중 이 서비스에서 느린 원인이 잡힌 비율')}
      ${meter(n.error_ratio, 'e', '에러율', '이 서비스를 거친 요청 중 이 서비스에서 에러가 난 비율(사용자 중단 제외)')}</span>
    </button>`;
  }

  function draw(box, P_) {
    const {nodes, edges, test} = P_;
    const W = box.clientWidth;
    if (!W) return;
    const layers = layout(nodes, edges);
    const C = layers.length, pad = 14, zoneGap = 18;
    const avail = W - pad * 2 - zoneGap;
    const CW = Math.round(Math.min(Math.max(avail * 0.13, 146), 196));
    const G = C > 1 ? Math.floor(Math.min(Math.max((avail - C * CW) / (C - 1), 56), 160)) : 0;
    const CH = 150, RG = 22, TOP = 34;
    const rows = Math.max(1, ...layers.map(c => c.length));
    let H = TOP + rows * CH + (rows - 1) * RG + 20;
    const pos = new Map(), colOf = new Map();
    const xOf = c => pad + c * (CW + G) + (c === C - 1 ? zoneGap : 0);
    layers.forEach((col, c) => {
      const h = col.length * CH + Math.max(col.length - 1, 0) * RG;
      const y0 = TOP + (H - TOP - 20 - h) / 2;
      col.forEach((n, i) => { pos.set(n.name, [xOf(c), y0 + i * (CH + RG)]); colOf.set(n.name, c); });
    });
    const inner = xOf(C - 1) + CW + pad;
    const zoneX = xOf(C - 1) - zoneGap / 2 - 6;
    const maxCalls = Math.max(1, ...edges.map(e => e.calls));
    const ext = new Set(nodes.filter(n => n.external).map(n => n.name));
    const hasIn = new Set(edges.map(e => e.target));
    const oneLine = G >= 84;
    const eHtml = [], lHtml = [];
    let flat = false; // 통로로 도는 선은 가로로 길어 라벨을 한 줄로 쓴다
    let lane = 0;
    edges.forEach((e, i) => {
      const [sx, sy] = pos.get(e.source), [tx, ty] = pos.get(e.target);
      const cs = colOf.get(e.source), ct = colOf.get(e.target);
      const x1 = sx + CW, y1 = sy + CH / 2, x2 = tx - 2, y2 = ty + CH / 2;
      let d, mid;
      if (ct === cs + 1) {
        const c = (x2 - x1) * 0.5;
        d = `M${x1},${y1} C${x1 + c},${y1} ${x2 - c},${y2} ${x2},${y2}`;
        mid = [(x1 + x2) / 2, (y1 + y2) / 2];
      } else if (ct > cs + 1) { // 열을 건너뛰는 선: 사이 열 카드 아래 통로로 돌아간다
        let low = 0;
        for (let c = cs + 1; c < ct; c++) layers[c].forEach(n => { low = Math.max(low, pos.get(n.name)[1] + CH); });
        const yc = low + 18 + lane++ * 22, xa = x1 + G / 2, xb = x2 - (tx - xOf(ct - 1) - CW) / 2, r = 14;
        H = Math.max(H, yc + 22);
        d = `M${x1},${y1} C${xa},${y1} ${xa},${yc} ${xa + r},${yc} L${xb - r},${yc} C${xb},${yc} ${xb},${y2} ${x2},${y2}`;
        mid = [(xa + xb) / 2, yc];
        flat = true;
      } else { // 같은 열이나 되돌아가는 선: 카드 아래쪽으로 돌아간다
        const ax = sx + CW / 2, ay = sy + CH, bx = tx + CW / 2, by = ty + CH, lo = Math.max(ay, by) + 14;
        d = `M${ax},${ay} C${ax},${lo} ${bx},${lo} ${bx},${by}`;
        mid = [(ax + bx) / 2, lo - 4];
      }
      const w = (1.4 + 6.5 * Math.sqrt(e.calls / maxCalls)).toFixed(2);
      const out = ext.has(e.target) && !ext.has(e.source);
      const er = e.calls ? (e.errors || 0) / e.calls : 0;
      eHtml.push(`<g class="mp-e${out ? ' out' : ''}${er >= 0.05 ? ' bad' : er >= 0.01 ? ' warn' : ''}" data-e="${i}" tabindex="0" role="img" aria-label="${esc(`${nameOf(byN(nodes, e.source))}에서 ${nameOf(byN(nodes, e.target))}로 ${fmtInt(e.calls)}회, 평균 ${fmtMs(e.avg_ms)}`)}">
        <path class="hit" d="${d}"/><path class="ln" d="${d}" style="stroke-width:${w}px" marker-end="url(#mpArrow${er >= 0.05 ? 'B' : er >= 0.01 ? 'W' : out ? 'O' : ''})"/></g>`);
      const one = oneLine || flat;
      flat = false;
      lHtml.push(`<span class="mp-lb${one ? '' : ' mp-two'}" data-e="${i}" style="left:${mid[0].toFixed(1)}px;top:${mid[1].toFixed(1)}px">${one ? `${esc(fmtMs(e.avg_ms))} · ${esc(fmtInt(e.calls))}회` : `<b>${esc(fmtMs(e.avg_ms))}</b>${esc(fmtInt(e.calls))}회`}</span>`);
    });
    const outCol = layers[C - 1];
    box.innerHTML = `<div class="mp-canvas" style="width:${inner}px;height:${H}px">
      <div class="mp-zone" style="left:${zoneX}px"><span class="mp-zl">회사 밖</span></div>
      <svg class="mp-svg" width="${inner}" height="${H}" aria-hidden="true">
        <defs>${[['', ''], ['O', ' out'], ['W', ' warn'], ['B', ' bad']].map(([k, c]) => `<marker id="mpArrow${k}" viewBox="0 0 10 10" refX="9" refY="5" markerUnits="userSpaceOnUse" markerWidth="9" markerHeight="9" orient="auto"><path d="M0,1L10,5L0,9z" class="ah${c}"/></marker>`).join('')}</defs>
        ${eHtml.join('')}</svg>
      ${lHtml.join('')}
      ${nodes.map(n => { const [x, y] = pos.get(n.name); return `<div class="mp-slot" style="left:${x}px;top:${y}px;width:${CW}px;height:${CH}px">${cardHtml(n, !hasIn.has(n.name), test)}</div>`; }).join('')}
      ${outCol.length ? '' : `<p class="mp-none" style="left:${xOf(C - 1)}px;width:${CW}px;top:${TOP + 8}px">이 기간에 회사 밖(외부 LLM·웹 검색)으로 나간 호출 없음</p>`}
    </div><div class="mp-tip" role="tooltip" hidden></div>`;
  }
  const byN = (nodes, name) => nodes.find(n => n.name === name) || {name};

  /* ---------- 아래 자세히 보기 ---------- */
  function sideHtml(P_) {
    const n = MS.sel && P_.nodes.find(x => x.name === MS.sel);
    if (!n) return `<div class="mp-hint">카드를 누르면 그 서비스의 self time 상위 구간과 오래 걸린 요청이 여기에 나옵니다.</div>`;
    const inc = P_.allEdges.filter(e => e.target === n.name), outE = P_.allEdges.filter(e => e.source === n.name);
    const hiddenIn = MS.tests ? [] : inc.filter(e => P_.test.has(e.source));
    const callers = inc.filter(e => !hiddenIn.includes(e));
    const nm = x => esc(nameOf(byN(P_.all, x)));
    const steps = asList(n.slow_steps), slow = asList(n.slow_traces), causes = asList(n.causes);
    const smax = Math.max(1, ...steps.map(s => s.own_avg_ms || 0));
    const svc = kindOf(n) === 'service';
    const listOwner = svc ? n.name : (callers[0] || inc[0] || {}).source;
    const rel = (lab, arr, key) => (arr.length ? `<div class="mp-rel"><span>${lab}</span>${arr.map(e => `<button type="button" class="mp-chip" data-go="${esc(e[key])}">${nm(e[key])} <small>${esc(fmtInt(e.calls))}회</small></button>`).join('')}</div>` : '');
    return `<section class="mp-s1">
        <div class="mp-sh">${icon(iconOf(n))}<div><b>${esc(nameOf(n))}</b>${rawOf(n) ? ` <span class="mute">${esc(n.name)}</span>` : ''}<div class="mute">${esc(n.external ? `회사 밖 · ${KIND_TEXT[kindOf(n)] || '외부 서비스'}` : svc ? '추적되는 서비스' : `${KIND_TEXT[kindOf(n)] || ''} · 부른 쪽 구간으로 집계`)}</div></div></div>
        <dl class="mp-kv">
          <div><dt>호출</dt><dd>${esc(fmtInt(n.calls))}</dd></div>
          <div><dt>평균</dt><dd>${esc(fmtMs(n.avg_ms))}</dd></div>
          <div><dt>p90</dt><dd>${esc(fmtMs(n.p90_ms))}</dd></div>
          <div><dt>에러율</dt><dd>${esc(fmtPct(n.error_ratio))}</dd></div>
        </dl>
        ${rel('부른 쪽', callers, 'source')}${rel('부르는 곳', outE.filter(e => MS.tests || !P_.test.has(e.target)), 'target')}
        ${hiddenIn.length ? `<p class="mp-fn">숨긴 시험용 서비스에서 온 호출 ${esc(fmtInt(hiddenIn.reduce((s, e) => s + e.calls, 0)))}회가 위 숫자에 포함됨</p>` : ''}
        <div class="mp-cz"><span class="mp-sub">느린 원인 <span class="mute">${esc(fmtPct(n.cause_ratio))}의 요청</span></span>
          ${causes.length ? `<ul>${causes.slice(0, 5).map(c => `<li><span>${esc(RULES[c.rule_id] || c.rule_id)}</span><b>${esc(fmtInt(c.requests))}건</b></li>`).join('')}</ul>` : '<p class="mute">잡힌 원인 없음</p>'}</div>
        ${listOwner ? `<a class="mp-go" href="#/traces" data-list="${esc(listOwner)}">${svc ? '이 서비스의 요청 목록' : `${nm(listOwner)}의 요청 목록`}</a>` : ''}
      </section>
      <section class="mp-s2"><div class="mp-sub">self time 상위 구간 <span class="mute">자식 구간 시간 제외, 평균</span></div>
        ${steps.length ? `<ol class="mp-steps">${steps.map(s => `<li title="${esc(s.name)}"><span class="mp-snm">${esc(s.name)}</span>
          <span class="mp-sbar"><i style="width:${((s.own_avg_ms || 0) / smax * 100).toFixed(1)}%"></i></span>
          <span class="v"><b>${esc(fmtMs(s.own_avg_ms))}</b><small>p90 ${esc(fmtMs(s.own_p90_ms))} · ${esc(fmtInt(s.calls))}회</small></span></li>`).join('')}</ol>` : '<p class="mute">구간 기록 없음(분석 API 가 구간별 시간을 주지 않음)</p>'}
      </section>
      <section class="mp-s3"><div class="mp-sub">오래 걸린 요청 <span class="mute">이 서비스에서 보낸 시간 순</span></div>
        ${slow.length ? `<ul class="mp-slow">${slow.map(t => `<li><a href="#/trace/${encodeURIComponent(t.trace_id)}"><span class="q">${esc(t.query || t.trace_id.slice(0, 16))}</span><span class="w">${esc(when(t.start_us))}</span><b>${esc(fmtMs(t.ms))}</b></a></li>`).join('')}</ul>` : '<p class="mute">요청 기록 없음</p>'}
      </section>`;
  }

  /* ---------- 강조·툴팁 ---------- */
  function focus(root, P_, set) {
    const cv = root.querySelector('.mp-canvas');
    if (!cv) return;
    cv.classList.toggle('mp-focus', !!set);
    cv.querySelectorAll('.on').forEach(el => el.classList.remove('on'));
    if (!set) return;
    set.nodes.forEach(n => cv.querySelector(`.mp-card[data-n="${CSS.escape(n)}"]`)?.classList.add('on'));
    set.edges.forEach(i => cv.querySelectorAll(`[data-e="${i}"]`).forEach(el => el.classList.add('on')));
  }
  const edgeSet = (P_, i) => ({nodes: [P_.edges[i].source, P_.edges[i].target], edges: [i]});
  const nodeSet = (P_, name) => {
    const es = P_.edges.map((e, i) => [e, i]).filter(([e]) => e.source === name || e.target === name);
    return {nodes: [name, ...es.map(([e]) => (e.source === name ? e.target : e.source))], edges: es.map(([, i]) => i)};
  };
  function tipHtml(P_, e) {
    const row = (k, v) => `<div><span>${k}</span><b>${esc(v)}</b></div>`;
    return `<div class="t">${esc(nameOf(byN(P_.nodes, e.source)))} → ${esc(nameOf(byN(P_.nodes, e.target)))}</div>
      ${row('호출', `${fmtInt(e.calls)}회`)}${row('분당', `${(e.calls / (MAP_RANGES.find(([k]) => k === MS.range)[2] / 60)).toFixed(2)}회`)}${row('평균', fmtMs(e.avg_ms))}${e.p90_ms != null ? row('p90', fmtMs(e.p90_ms)) : ''}${e.errors != null ? row('에러', `${fmtInt(e.errors)}회 (${fmtPct(e.calls ? e.errors / e.calls : 0)})`) : ''}`;
  }
  function showTip(box, html, x, y) {
    const tip = box.querySelector('.mp-tip');
    if (!tip) return;
    tip.innerHTML = html;
    tip.hidden = false;
    const r = box.getBoundingClientRect(), tw = tip.offsetWidth, th = tip.offsetHeight;
    let lx = x - r.left + box.scrollLeft + 14, ly = y - r.top + 14;
    if (lx + tw > box.scrollLeft + box.clientWidth - 4) lx = x - r.left + box.scrollLeft - tw - 14;
    if (ly + th > box.clientHeight - 4) ly = y - r.top - th - 10;
    tip.style.left = `${lx}px`; tip.style.top = `${Math.max(ly, 4)}px`;
  }

  /* ---------- 주소·화면 ---------- */
  function toHash() {
    const p = new URLSearchParams();
    if (MS.range !== '24h') p.set('range', MS.range);
    if (MS.tests) p.set('tests', '1');
    if (MS.sel) p.set('svc', MS.sel);
    const u = new URL(location.href);
    u.hash = `#/map${p.toString() ? `?${p}` : ''}`;
    history.replaceState(null, '', u.pathname + u.search + u.hash);
  }
  const barHtml = () => `<div class="chips mp-bar" role="group" aria-label="보는 범위">
      <span class="seg" role="group" aria-label="기간">${MAP_RANGES.map(([k, l]) => `<button type="button" data-mrange="${k}" aria-pressed="${MS.range === k}">최근 ${esc(l)}</button>`).join('')}</span>
      <label class="mp-chk"><input type="checkbox" id="mpTests"${MS.tests ? '' : ' checked'}> 시험용 서비스 숨기기</label>
      <span class="sp"></span><span class="mute" id="mpSum"></span></div>`;
  const legendHtml = () => `<div class="mp-legend" aria-label="읽는 법">
      <span><svg width="34" height="10" aria-hidden="true"><path d="M1 5h32" class="lg-thin"/></svg><svg width="34" height="10" aria-hidden="true"><path d="M1 5h32" class="lg-thick"/></svg>선 굵기: 호출 수</span>
      <span><i class="lg-lab">1.2s · 28회</i>선 라벨: 평균 응답 시간 · 호출 수</span>
      <span><svg width="34" height="10" aria-hidden="true"><path d="M1 5h32" class="lg-out"/></svg>회사 밖으로 나간 호출</span>
      <span><i class="lg-virt"></i>점선 테두리: 직접 추적되지 않는 대상(부른 쪽 구간으로 집계)</span>
      <span><i class="mp-st warn">주의</i>에러율 1% 이상 또는 느린 원인 20% 이상(카드), 에러율 1% 이상(선)</span>
      <span><i class="mp-st bad">문제</i>에러율 5% 이상(카드·선)</span></div>`;
  const tableHtml = P_ => `<details class="mp-tbl"><summary>표로 보기</summary><table><thead><tr><th>서비스</th><th>구분</th><th class="num">호출</th><th class="num">평균</th><th class="num">p90</th><th class="num">느린 원인</th><th class="num">에러율</th></tr></thead><tbody>
    ${P_.nodes.map(n => `<tr><td>${esc(nameOf(n))}${rawOf(n) ? ` <span class="mute">${esc(n.name)}</span>` : ''}</td><td>${n.external ? '회사 밖' : '회사 안'}${P_.test.has(n.name) ? ' · 시험용' : ''}</td><td class="num">${esc(fmtInt(n.calls))}</td><td class="num">${esc(fmtMs(n.avg_ms))}</td><td class="num">${esc(fmtMs(n.p90_ms))}</td><td class="num">${esc(fmtPct(n.cause_ratio))}</td><td class="num">${esc(fmtPct(n.error_ratio))}</td></tr>`).join('')}</tbody></table></details>`;

  ROUTES.map = async (r, token) => {
    crumb(['서비스 지도']);
    if (MAP_RANGES.some(([k]) => k === r.q.get('range'))) MS.range = r.q.get('range');
    MS.tests = r.q.get('tests') === '1';
    MS.sel = r.q.get('svc') || null;
    view.innerHTML = `<div class="pad mp">${barHtml()}<div id="mpBody">${loadingHtml()}</div></div>`;
    let P_ = null, data = null;
    const box = () => $('map');
    const redraw = () => { if (box() && P_) { draw(box(), P_); if (MS.sel) focusSel(); } };
    const focusSel = () => { const c = box() && box().querySelector(`.mp-card[data-n="${CSS.escape(MS.sel)}"]`); if (c) c.classList.add('sel'); };
    const render = async () => {
      P_ = prepare(data);
      if (MS.sel && !P_.nodes.some(n => n.name === MS.sel)) MS.sel = null;
      toHash();
      const lab = MAP_RANGES.find(([k]) => k === MS.range)[1];
      const body = $('mpBody');
      if (!P_.all.length) {
        $('mpSum').textContent = '';
        const html = await emptyHtml(`최근 ${lab} 동안 기록된 요청이 없습니다. 기간을 넓히거나 채팅 화면에서 질문을 보내면 몇 초 뒤 나타납니다.`);
        if (token === gen) body.innerHTML = html;
        return;
      }
      if (!P_.nodes.length) {
        $('mpSum').textContent = '';
        body.innerHTML = `<div class="state" role="status"><b>시험용 서비스만 기록돼 있습니다</b><p>최근 ${esc(lab)} 동안 실제 서비스 요청이 없습니다. 시험용 서비스를 보거나 기간을 넓혀 보세요.</p><button class="btn" data-act="mptests">시험용 서비스 보기</button></div>`;
        return;
      }
      const outCalls = P_.edges.filter(e => byN(P_.nodes, e.target).external && !byN(P_.nodes, e.source).external);
      const outN = outCalls.reduce((s, e) => s + e.calls, 0);
      $('mpSum').textContent = `서비스 ${P_.nodes.length}개 · 회사 밖 호출 ${outN ? `${fmtInt(outN)}회(${[...new Set(outCalls.map(e => nameOf(byN(P_.nodes, e.target))))].join(', ')})` : '없음'}`;
      body.innerHTML = `<div class="mp-wrap"><div class="mp-flow" aria-hidden="true">요청 흐름 →</div><div class="mp-map" id="map" role="group" aria-label="서비스 지도"></div></div>
        ${legendHtml()}
        <div class="mp-side" id="mpSide" aria-live="polite">${sideHtml(P_)}</div>
        ${tableHtml(P_)}`;
      onResize(box(), redraw);
      redraw();
    };
    const load = async () => {
      $('mpBody').innerHTML = loadingHtml();
      const span = MAP_RANGES.find(([k]) => k === MS.range)[2], now = Date.now() * 1000;
      const p = new URLSearchParams({from: String(Math.round(now - span * 1e6)), to: String(Math.round(now))});
      const d = await api(`/api/service-map?${p}`);
      if (token !== gen) return;
      data = d;
      await render();
    };
    const fail = err => { if (token === gen) $('mpBody').innerHTML = errorHtml(err); };
    await load().catch(fail);
    const select = name => {
      MS.sel = MS.sel === name ? null : name;
      toHash();
      box().querySelectorAll('.mp-card').forEach(c => { const on = c.dataset.n === MS.sel; c.classList.toggle('sel', on); c.setAttribute('aria-pressed', String(on)); });
      $('mpSide').innerHTML = sideHtml(P_);
      if (MS.sel) $('mpSide').scrollIntoView({block: 'nearest', behavior: matchMedia('(prefers-reduced-motion: reduce)').matches ? 'auto' : 'smooth'});
    };
    view.onclick = e => {
      const t = e.target;
      const rg = t.closest('[data-mrange]');
      if (rg) { MS.range = rg.dataset.mrange; view.querySelectorAll('[data-mrange]').forEach(b => b.setAttribute('aria-pressed', String(b === rg))); toHash(); load().catch(fail); return; }
      if (t.closest('[data-act=mptests]')) { MS.tests = true; $('mpTests').checked = false; render().catch(fail); return; }
      const card = t.closest('.mp-card');
      if (card) { select(card.dataset.n); return; }
      const go = t.closest('[data-go]');
      if (go) { if (P_.nodes.some(n => n.name === go.dataset.go)) select(go.dataset.go); return; }
      const ls = t.closest('[data-list]');
      if (ls && typeof LF === 'object') { e.preventDefault(); LF.service = ls.dataset.list; LF.bin = null; location.hash = '#/traces'; }
    };
    view.onchange = e => { if (e.target.id === 'mpTests') { MS.tests = !e.target.checked; render().catch(fail); } };
    view.onkeydown = e => { if (e.key === 'Escape' && MS.sel) select(MS.sel); };
    const hover = (e, on) => {
      const b = box();
      if (!b || !P_) return;
      const g = e.target.closest && e.target.closest('.mp-e, .mp-lb');
      const c = e.target.closest && e.target.closest('.mp-card');
      if (on && g) {
        const i = +g.dataset.e;
        focus(b, P_, edgeSet(P_, i));
        const r = g.getBoundingClientRect();
        showTip(b, tipHtml(P_, P_.edges[i]), e.clientX || r.left + r.width / 2, e.clientY || r.top + r.height / 2);
      } else if (on && c) {
        focus(b, P_, nodeSet(P_, c.dataset.n));
        b.querySelector('.mp-tip').hidden = true;
      } else {
        focus(b, P_, null);
        const tip = b.querySelector('.mp-tip');
        if (tip) tip.hidden = true;
      }
    };
    view.onmouseover = e => { if (e.target.closest && e.target.closest('#map')) hover(e, true); };
    view.onmousemove = e => { const g = e.target.closest && e.target.closest('#map .mp-e, #map .mp-lb'); if (g) hover(e, true); };
    view.onmouseout = e => { if (!e.relatedTarget || !e.relatedTarget.closest || !e.relatedTarget.closest('#map .mp-e, #map .mp-lb, #map .mp-card')) hover(e, false); };
    view.onfocusin = e => { if (e.target.closest('#map')) hover(e, true); };
    view.onfocusout = e => hover(e, false);
  };
  // app.js 가 읽히면서 이미 옛 지도 화면으로 한 번 그렸으면 다시 그린다(옛 호출은 token 이 바뀌어 그만둔다)
  if (parseHash().name === 'map') route();
})();
