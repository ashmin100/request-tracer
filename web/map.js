/* 서비스 지도. app.js 다음에 읽혀 ROUTES.map 을 덮어쓴다.
   app.js 의 공용 함수(api, esc, crumb, view, gen, loadingHtml, errorHtml, emptyHtml, stateHtml, fmtMs, fmtInt, fmtPct,
   svcLabel, RULES, LF, onResize)를 그대로 쓴다. 데이터는 /api/service-map 응답. */
'use strict';
(() => {
  const MAP_RANGES = LONG_RANGES;
  // rnode: 주소를 고른 카드. 다른 카드에 같은 이름의 주소가 있어도 그 카드로 들어온 것만 거른다
  const MS = {range: '24h', tests: false, sel: null, route: null, rnode: null, flow: -1, win: null, limit: null};  // win: 지금 지도를 그린 [from, to](µs), limit: 읽기 한도에 닿았으면 그 한도
  // 시험용으로 띄운 서비스. 이 서비스에서만 불린 대상(가짜 모델 등)도 시험용으로 본다
  const TEST_RE = /-test$|selftest|^unknown_service(:|$)/i;
  const NAME = {
    aichatter: 'AI 서버', 'demo-spring': '웹 서버', 'demo-spring-test': '웹 서버', 'demo-front': '브라우저',
    vllm: '사내 LLM', elasticsearch: 'Elasticsearch', 'file-server': '파일 서버', database: 'DB',
    'web-search': '웹 검색', 'web-page': '웹 페이지 읽기', openai: 'OpenAI', anthropic: 'Anthropic', google: 'Google Gemini',
    gemini: 'Google Gemini', llm: 'LLM(제공자 기록 없음)', 'tracer-selftest': 'Tracer 자체 점검',
  };
  const KIND_TEXT = {llm: 'LLM', es: '검색 저장소', file: '파일 저장소', db: 'DB', search: '웹 검색 도구', url: '웹 페이지 읽기 도구'};
  // 카드 한 줄 설명. 서비스가 무엇을 맡는지(이름만으로 모르는 것)를 적는다
  const DESC = {
    'demo-front': '질문을 보내고 답을 받는 채팅 화면(시연용)',
    'demo-spring': '채팅 기록 저장·AI 서버로 질문 전달(시연용)',
    'demo-spring-test': '시험용으로 띄운 웹 서버',
    aichatter: '문서 검색·도구 실행·답변 생성을 맡는 AI 서버',
    vllm: '답변을 만드는 사내 모델 서버',
    elasticsearch: '학습한 문서 조각을 찾고 저장하는 검색 저장소',
    'file-server': '첨부 파일 원본을 내려받는 곳',
    database: '채팅방·메시지·사용량을 저장하는 DB',
    'web-search': '웹 검색 도구. 검색어가 밖으로 나간다',
    'web-page': '웹 페이지를 읽는 도구. 주소가 밖으로 나간다',
    openai: '회사 밖 모델. 보낸 내용이 밖으로 나간다',
    anthropic: '회사 밖 모델. 보낸 내용이 밖으로 나간다',
    google: '회사 밖 모델. 보낸 내용이 밖으로 나간다',
    gemini: '회사 밖 모델. 보낸 내용이 밖으로 나간다',
  };
  const descOf = n => DESC[n.name] || (kindOf(n) === 'llm' ? (n.external ? DESC.openai : DESC.vllm) : '');
  // 바뀐 점: 버전이 바뀌었으면 바뀌기 전·후, 아니면 지난 기간·이번 기간을 비교한다. 양쪽 다 호출 20회 이상일 때만 표시
  const CH_MIN_CALLS = 20, CH_SLOW = 1.5, CH_ERR = 0.02;
  function changeOf(n) {
    const c = n.change;
    if (!c) return null;
    const v = c.version || null;
    const [a, b] = v ? [v.before, v.after] : [c.prev, {calls: n.calls, p90_ms: n.p90_ms, error_ratio: n.error_ratio}];
    const ok = a && b && a.calls >= CH_MIN_CALLS && b.calls >= CH_MIN_CALLS;
    const slower = ok && a.p90_ms > 0 && b.p90_ms / a.p90_ms >= CH_SLOW;
    const moreErr = ok && (b.error_ratio || 0) - (a.error_ratio || 0) >= CH_ERR;
    const tags = [];
    if (v) tags.push('새 버전');
    if (slower) tags.push(`느려짐 +${Math.round((b.p90_ms / a.p90_ms - 1) * 100)}%`);
    if (moreErr) tags.push(`에러 +${Math.round(((b.error_ratio || 0) - (a.error_ratio || 0)) * 100)}%p`);
    return {v, a, b, ok, slower, moreErr, tags};
  }
  // 패키지 의존성(depmap)에서 받은 서비스 이름 → 프로젝트. 지도를 다 그린 뒤에 채운다
  let DEPS = new Map();
  const depTag = n => { const d = DEPS.get(n.name); return d && d.vulnerable ? `취약 패키지 ${fmtInt(d.vulnerable)}개` : ''; };
  const secOf = n => { const s = n.security || {}; return {risky: (s.high || 0) + (s.mid || 0), out: s.external_calls || 0, ...s}; };
  const secTag = n => { const s = secOf(n); return [s.risky ? `위험 ${fmtInt(s.risky)}건` : '', s.out ? `회사 밖 ${fmtInt(s.out)}회` : ''].filter(Boolean).join(' · '); };
  // 표시 줄에 들어가는 것 전부. 카드 높이를 이 글자 수로 정한다
  const tagsOf = n => [...(changeOf(n)?.tags || []), ...[depTag(n), secTag(n)].filter(Boolean)];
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
    return {all, test, nodes: shown, edges: edges.filter(e => keep.has(e.source) && keep.has(e.target)), allEdges: edges,
      flow: d && d.flow, compare: d && d.compare};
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
    const raw = rawOf(n), ds = descOf(n), ch = changeOf(n), dt = depTag(n), secTxt = secTag(n);
    return `<button type="button" class="mp-card${st ? ` st-${st}` : ''}${kindOf(n) !== 'service' ? ' virt' : ''}${MS.sel === n.name ? ' sel' : ''}" data-n="${esc(n.name)}" aria-pressed="${MS.sel === n.name}">
      <span class="mp-hd">${icon(iconOf(n))}<span class="mp-nm"><b>${esc(nameOf(n))}</b>${raw ? `<small>${esc(raw)}</small>` : ''}</span>${st ? `<span class="mp-st" title="에러율 5% 이상: 문제, 에러율 1% 이상 또는 느린 원인 20% 이상: 주의">${esc(ST_TEXT[st])}</span>` : ''}${test.has(n.name) ? '<span class="mp-tt">시험용</span>' : ''}</span>
      ${ds ? `<span class="mp-ds" title="${esc(ds)}">${esc(ds)}</span>` : ''}
      ${ch && ch.tags.length || dt || secTxt ? `<span class="mp-chgs"${ch && ch.tags.length ? ` title="${esc(ch.v ? '이 기간에 버전이 바뀜. 카드를 누르면 바뀌기 전·후 비교' : '지난 기간과 비교해 달라짐. 카드를 누르면 비교')}"` : ''}>${(ch ? ch.tags : []).map(t => `<i class="mp-chg${t === '새 버전' ? '' : ' hot'}">${esc(t)}</i>`).join('')}${dt ? `<i class="mp-chg dep" title="보안 공지가 있는 패키지 수(개발용 포함). 카드를 누르면 아래에 패키지 의존성 링크">${esc(dt)}</i>` : ''}${secTxt ? `<i class="mp-chg sec" title="이 서비스를 거친 요청 중 보안 위험 높음·중간인 요청 수, 회사 밖으로 나간 호출 수">${esc(secTxt)}</i>` : ''}</span>` : ''}
      <span class="mp-big"><b>${esc(fmtInt(n.calls))}</b><span class="mp-u">${root ? '요청 시작' : '호출'}</span></span>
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
    // 설명은 두 줄까지. 표시 줄이 있으면 한 줄, 글자가 18자를 넘을 때마다 한 줄씩 더 높인다
    const tagLen = Math.max(0, ...nodes.map(n => tagsOf(n).join('').length + tagsOf(n).length * 3));
    const CH = 188 + (tagLen ? 24 + (Math.ceil(tagLen / 18) - 1) * 22 : 0), RG = 22, TOP = 34;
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
    const ds = descOf(n);
    return `<section class="mp-s1">
        <div class="mp-sh">${icon(iconOf(n))}<div><b>${esc(nameOf(n))}</b>${rawOf(n) ? ` <span class="mute">${esc(n.name)}</span>` : ''}<div class="mute">${esc(n.external ? `회사 밖 · ${KIND_TEXT[kindOf(n)] || '외부 서비스'}` : svc ? '추적되는 서비스' : `${KIND_TEXT[kindOf(n)] || ''} · 부른 쪽 구간으로 집계`)}</div></div></div>
        ${ds ? `<p class="mp-dsl">${esc(ds)}</p>` : ''}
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
      <section class="mp-s2">${routesHtml(n, svc, callers.length)}<div class="mp-sub">self time 상위 구간 <span class="mute">자식 구간 시간 제외, 평균</span></div>
        ${steps.length ? `<ol class="mp-steps">${steps.map(s => `<li title="${esc(s.name)}"><span class="mp-snm">${esc(s.name)}</span>
          <span class="mp-sbar"><i style="width:${((s.own_avg_ms || 0) / smax * 100).toFixed(1)}%"></i></span>
          <span class="v"><b>${esc(fmtMs(s.own_avg_ms))}</b><small>p90 ${esc(fmtMs(s.own_p90_ms))} · ${esc(fmtInt(s.calls))}회</small></span></li>`).join('')}</ol>` : '<p class="mute">구간 기록 없음(분석 API 가 구간별 시간을 주지 않음)</p>'}
      </section>
      <section class="mp-s3">${changeHtml(n, P_)}${securityHtml(n, svc)}${depsHtml(n)}<div class="mp-sub">오래 걸린 요청 <span class="mute">이 서비스에서 보낸 시간 순</span></div>
        ${slow.length ? `<ul class="mp-slow">${slow.map(t => `<li><a href="#/trace/${encodeURIComponent(t.trace_id)}"><span class="q">${esc(t.query || t.trace_id.slice(0, 16))}</span><span class="w">${esc(when(t.start_us))}</span><b>${esc(fmtMs(t.ms))}</b></a></li>`).join('')}</ul>` : '<p class="mute">요청 기록 없음</p>'}
      </section>`;
  }

  // 주소별: 추적되는 서비스는 들어온 주소(처음 시작한 서비스는 시작한 요청), 그 밖 대상은 어느 주소를 처리하다 부른 것인지
  function routesHtml(n, svc, hasCallers) {
    const rows = asList(n.routes);
    if (!rows.length) return '';
    const title = !svc ? '어느 주소에서 온 호출' : hasCallers ? '들어온 주소' : '시작한 요청';
    // 고정 자료는 저장해 둔 지도 한 장뿐이라 주소로 다시 그릴 수 없다. 누를 수 없는 줄로만 보여 준다
    const row = r => `<span class="rt">${esc(r.route)}</span><span class="v"><b>${esc(fmtInt(r.calls))}회</b><small>p90 ${esc(fmtMs(r.p90_ms))}${r.errors ? ` · 에러 ${esc(fmtInt(r.errors))}` : ''}</small></span>`;
    // 카드의 호출 수에는 사전 확인(OPTIONS)·서버 기동 같은 요청도 들어 있어 이 목록 합계와 다를 수 있다
    return `<div class="mp-sub">${title} <span class="mute">사용자가 보낸 요청만${FIX ? '' : ' · 누르면 그 주소를 거친 요청만으로 지도를 다시 그림'}</span></div>
      <ul class="mp-rts">${rows.slice(0, 6).map(r => FIX ? `<li><div class="mp-rt">${row(r)}</div></li>`
        : `<li><button type="button" data-route="${esc(r.route)}" aria-pressed="${MS.route === r.route && (!MS.rnode || MS.rnode === n.name)}">${row(r)}</button></li>`).join('')}</ul>`;
  }
  function changeHtml(n, P_) {
    const ch = changeOf(n);
    const cmp = P_.compare || {};
    if (!ch) {
      if (!P_.compare) return '';  // 분석 서버가 아직 비교를 계산하지 않음
      const why = [cmp.versions ? '' : '기록에 버전 칸이 없음', cmp.prev ? '' : MS.range === 'all' ? '전체 기간이라 지난 기간이 없음' : '지난 기간 기록이 없음'].filter(Boolean).join(', ');
      return `<div class="mp-sub">바뀐 점</div><p class="mute mp-chn">비교할 기록 없음${why ? `(${esc(why)})` : ''}</p>`;
    }
    const col = (lab, x) => `<div><dt>${esc(lab)}</dt><dd>p90 <b>${esc(fmtMs(x.p90_ms))}</b><br>에러율 <b>${esc(fmtPct(x.error_ratio || 0))}</b><br><small>${esc(fmtInt(x.calls))}회</small></dd></div>`;
    const head = ch.v ? `버전 <code>${esc(ch.v.from || '기록 없음')}</code> → <code>${esc(ch.v.to)}</code>${ch.v.at_us ? ` <span class="mute">${esc(when(ch.v.at_us))}부터</span>` : ''}` : '지난 기간과 비교';
    return `<div class="mp-sub">바뀐 점</div><p class="mp-chh">${head}</p>
      <dl class="mp-cmp">${col(ch.v ? '바뀌기 전' : '지난 기간', ch.a)}${col(ch.v ? '바뀐 뒤' : '이번 기간', ch.b)}</dl>
      ${ch.ok ? '' : `<p class="mute mp-chn">한쪽 호출이 ${CH_MIN_CALLS}회 미만이라 느려짐·에러 표시는 하지 않음</p>`}`;
  }
  function securityHtml(n, svc) {
    if (!n.security) return '';
    const s = secOf(n);
    // 지도가 쓴 기간을 그대로 넘긴다. 보안 화면은 원래 시작을 정시·자정에 맞추므로 넘기지 않으면 숫자가 어긋난다
    const win = MS.win && MS.range !== 'all' ? `&from=${MS.win[0]}&to=${MS.win[1]}` : '';
    const href = `#/security?range=${encodeURIComponent(MS.range)}${svc ? `&service=${encodeURIComponent(n.name)}` : ''}${win}`;
    return `<div class="mp-sub">보안</div>
      <dl class="mp-kv mp-seck"><div><dt>위험 높음</dt><dd>${esc(fmtInt(s.high || 0))}</dd></div><div><dt>위험 중간</dt><dd>${esc(fmtInt(s.mid || 0))}</dd></div>
        <div><dt>회사 밖 호출</dt><dd>${esc(fmtInt(s.out))}</dd></div></dl>
      <p class="mute mp-chn">이 ${svc ? '서비스를' : '대상을'} 거친 요청 ${esc(fmtInt(s.requests || 0))}건 기준</p>
      <a class="mp-go" href="${href}">데이터 보안에서 보기</a>${!svc || MS.route ? `<p class="mute mp-chn">데이터 보안 화면은 ${svc ? '이 서비스의 모든 주소' : '이 기간의 모든 요청'} 기준이라 숫자가 다를 수 있음</p>`
        : MS.limit ? `<p class="mute mp-chn">요청이 많아 지도는 최근 ${esc(fmtInt(MS.limit))}건만 읽어서 데이터 보안 화면과 숫자가 다를 수 있음</p>` : ''}`;
  }
  function depsHtml(n) {
    const d = DEPS.get(n.name);
    if (!d) return '';
    return `<div class="mp-sub">패키지 의존성 <span class="mute">${esc(d.ref || '')} ${esc(d.commit || '')} 기준</span></div>
      <p class="mp-chh">${d.vulnerable ? `취약 패키지 <b>${esc(fmtInt(d.vulnerable))}개</b> <span class="mute">보안 공지가 있는 패키지, 개발용 포함</span>` : '보안 공지가 있는 패키지 없음'}</p>
      <a class="mp-go" href="#/deps?project=${encodeURIComponent(d.id)}">패키지 의존성에서 보기</a>`;
  }

  /* ---------- 대표 흐름 ---------- */
  const flowSteps = P_ => asList(P_.flow && P_.flow.steps).filter(s => P_.nodes.some(n => n.name === s.source) && P_.nodes.some(n => n.name === s.target));
  function flowHtml(P_) {
    const f = P_.flow, steps = flowSteps(P_);
    if (!f || MS.flow < 0 || !steps.length) return '';
    const i = Math.min(MS.flow, steps.length - 1), s = steps[i];
    const names = Object.entries(s.names || {}).sort((a, b) => b[1] - a[1]);
    const what = names.slice(0, 3).map(([k, c]) => `${k}${c > 1 ? ` ×${c}` : ''}`).join(', ') + (names.length > 3 ? ` 외 ${names.length - 3}가지` : '');
    return `<div class="mp-fl" role="region" aria-label="대표 흐름">
      <div class="mp-flh"><b>대표 흐름</b><span class="mute">${esc(f.route)} ${MS.route ? '를 거친 ' : ''}요청 ${esc(fmtInt(f.picked_from))}건 중 ${MS.route ? '전체 ' : ''}걸린 시간이 가운데인 요청</span>
        <a href="#/trace/${encodeURIComponent(f.trace_id)}">「${esc(f.query || f.trace_id.slice(0, 16))}」 ${esc(fmtMs(f.total_ms))}</a>
        <button type="button" class="btn" data-act="mpflow-close">닫기</button></div>
      <div class="mp-fls"><button type="button" class="btn" data-act="mpflow-prev" ${i ? '' : 'disabled'} aria-label="이전 단계">‹</button>
        <ol>${steps.map((_, k) => `<li class="${k === i ? 'on' : k < i ? 'done' : ''}"><button type="button" data-flow="${k}" aria-label="${k + 1}단계"></button></li>`).join('')}</ol>
        <span class="mp-fln"><b>${i + 1}/${steps.length}</b> ${esc(nameOf(byN(P_.nodes, s.source)))} → ${esc(nameOf(byN(P_.nodes, s.target)))}
          · ${esc(fmtInt(s.calls))}회 · <b>${esc(fmtMs(s.ms))}</b>${s.errors ? ` · 에러 ${esc(fmtInt(s.errors))}` : ''}<small>${esc(what)}</small></span>
        <button type="button" class="btn" data-act="mpflow-next" ${i < steps.length - 1 ? '' : 'disabled'} aria-label="다음 단계">›</button></div>
    </div>`;
  }
  function flowSet(P_) {
    const steps = flowSteps(P_);
    if (MS.flow < 0 || !steps.length) return null;
    const s = steps[Math.min(MS.flow, steps.length - 1)];
    const i = P_.edges.findIndex(e => e.source === s.source && e.target === s.target);
    return {nodes: [s.source, s.target], edges: i < 0 ? [] : [i]};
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
      ${row('호출', `${fmtInt(e.calls)}회`)}${MS.range === 'all' ? '' : row('분당', `${(e.calls / (MAP_RANGES.find(([k]) => k === MS.range)[2] / 60)).toFixed(2)}회`)}${row('평균', fmtMs(e.avg_ms))}${e.p90_ms != null ? row('p90', fmtMs(e.p90_ms)) : ''}${e.errors != null ? row('에러', `${fmtInt(e.errors)}회 (${fmtPct(e.calls ? e.errors / e.calls : 0)})`) : ''}`;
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
    if (MS.route) p.set('route', MS.route);
    if (MS.route && MS.rnode) p.set('rnode', MS.rnode);
    const u = new URL(location.href);
    u.hash = `#/map${p.toString() ? `?${p}` : ''}`;
    history.replaceState(null, '', u.pathname + u.search + u.hash);
  }
  const barHtml = () => `<div class="chips mp-bar" role="group" aria-label="보는 범위">
      <span class="seg" role="group" aria-label="기간">${MAP_RANGES.map(([k, l]) => `<button type="button" data-mrange="${k}" aria-pressed="${MS.range === k}">${esc(rangeName(l))}</button>`).join('')}</span>
      <label class="mp-chk"><input type="checkbox" id="mpTests"${MS.tests ? '' : ' checked'}> 시험용 서비스 숨기기</label>
      ${MS.route ? `<span class="mp-rtf">${MS.rnode ? `${esc(NAME[MS.rnode] || MS.rnode)}의 ` : ''}주소 <b>${esc(MS.route)}</b>를 거친 요청만<button type="button" class="btn" data-act="mproute-clear">전체 보기</button></span>` : ''}
      <button type="button" class="btn" data-act="mpflow" id="mpFlowBtn" aria-pressed="${MS.flow >= 0}">대표 흐름 보기</button>
      <span class="sp"></span><span class="mute" id="mpSum"></span></div>`;
  const legendHtml = P_ => `<div class="mp-legend" aria-label="읽는 법">
      <span><svg width="34" height="10" aria-hidden="true"><path d="M1 5h32" class="lg-thin"/></svg><svg width="34" height="10" aria-hidden="true"><path d="M1 5h32" class="lg-thick"/></svg>선 굵기: 호출 수</span>
      <span><i class="lg-lab">1.2s · 28회</i>선 라벨: 평균 응답 시간 · 호출 수</span>
      <span><svg width="34" height="10" aria-hidden="true"><path d="M1 5h32" class="lg-out"/></svg>회사 밖으로 나간 호출</span>
      <span><i class="lg-virt"></i>점선 테두리: 직접 추적되지 않는 대상(부른 쪽 구간으로 집계)</span>
      <span><i class="mp-st warn">주의</i>에러율 1% 이상 또는 느린 원인 20% 이상(카드), 에러율 1% 이상(선)</span>
      <span><i class="mp-st bad">문제</i>에러율 5% 이상(카드·선)</span>
      ${P_.compare ? `<span title="버전이 바뀌었으면 바뀌기 전과, 버전 기록이 없으면 지난 기간과 비교한다. p90 ${CH_SLOW}배 이상이면 느려짐, 에러율 ${CH_ERR * 100}%p 이상 오르면 에러 표시(양쪽 호출 ${CH_MIN_CALLS}회 이상일 때)"><i class="mp-chg">새 버전</i><i class="mp-chg hot">느려짐 +62%</i>바뀐 점(누르면 전·후 비교)</span>` : ''}
      <span title="이 서비스를 거친 요청 중 보안 위험 높음·중간인 요청 수, 회사 밖으로 나간 호출 수"><i class="mp-sec">위험 1건</i>보안 위험 요청</span></div>`;
  const tableHtml = P_ => `<details class="mp-tbl"><summary>표로 보기</summary><table><thead><tr><th>서비스</th><th>구분</th><th class="num">호출</th><th class="num">평균</th><th class="num">p90</th><th class="num">느린 원인</th><th class="num">에러율</th></tr></thead><tbody>
    ${P_.nodes.map(n => `<tr><td>${esc(nameOf(n))}${rawOf(n) ? ` <span class="mute">${esc(n.name)}</span>` : ''}</td><td>${n.external ? '회사 밖' : '회사 안'}${P_.test.has(n.name) ? ' · 시험용' : ''}</td><td class="num">${esc(fmtInt(n.calls))}</td><td class="num">${esc(fmtMs(n.avg_ms))}</td><td class="num">${esc(fmtMs(n.p90_ms))}</td><td class="num">${esc(fmtPct(n.cause_ratio))}</td><td class="num">${esc(fmtPct(n.error_ratio))}</td></tr>`).join('')}</tbody></table></details>`;

  ROUTES.map = async (r, token) => {
    crumb(['서비스 지도']);
    if (MAP_RANGES.some(([k]) => k === r.q.get('range'))) MS.range = r.q.get('range');
    MS.tests = r.q.get('tests') === '1';
    MS.sel = r.q.get('svc') || null;
    MS.route = r.q.get('route') || null;
    MS.rnode = MS.route ? r.q.get('rnode') || null : null;
    MS.flow = -1;
    DEPS = new Map();
    view.innerHTML = `<div class="pad mp">${barHtml()}<div id="mpBody">${loadingHtml()}</div></div>`;
    let P_ = null, data = null;
    const box = () => $('map');
    const redraw = () => { if (box() && P_) { draw(box(), P_); if (MS.sel) focusSel(); focus(box(), P_, flowSet(P_)); } };
    const showFlow = () => {
      const fl = $('mpFlow'), btn = $('mpFlowBtn');
      if (btn) { btn.setAttribute('aria-pressed', String(MS.flow >= 0)); btn.disabled = !flowSteps(P_ || {nodes: []}).length; }
      if (!fl || !P_) return;
      fl.innerHTML = flowHtml(P_);
      if (box()) focus(box(), P_, flowSet(P_));
    };
    const focusSel = () => { const c = box() && box().querySelector(`.mp-card[data-n="${CSS.escape(MS.sel)}"]`); if (c) c.classList.add('sel'); };
    const render = async (mine = seq) => {
      P_ = prepare(data);
      if (MS.sel && !P_.nodes.some(n => n.name === MS.sel)) MS.sel = null;
      toHash();
      const lab = MAP_RANGES.find(([k]) => k === MS.range)[1];
      const body = $('mpBody');
      if (!P_.all.length) {
        $('mpSum').textContent = '';
        const html = MS.route && !(await storeDown()) ? `<div class="state" role="status"><b>이 주소를 거친 요청이 없습니다</b><p>${esc(rangeName(lab))} 동안 <code>${esc(MS.route)}</code> 를 거친 요청이 없습니다. 기간을 넓히거나 주소 거르기를 푸세요.</p><button class="btn" data-act="mproute-clear">전체 보기</button></div>`
          : await emptyHtml(`${rangeName(lab)} 동안 기록된 요청이 없습니다. ${MS.range === 'all' ? '' : '기간을 넓히거나 '}채팅 화면에서 질문을 보내면 몇 초 뒤 나타납니다.`);
        if (token === gen && mine === seq) body.innerHTML = html;  // 기다리는 사이 다른 기간·주소를 눌렀으면 덮지 않는다
        return;
      }
      if (!P_.nodes.length) {
        $('mpSum').textContent = '';
        body.innerHTML = `<div class="state" role="status"><b>시험용 서비스만 기록돼 있습니다</b><p>${esc(rangeName(lab))} 동안 실제 서비스 요청이 없습니다. 시험용 서비스를 보거나 기간을 넓혀 보세요.</p><button class="btn" data-act="mptests">시험용 서비스 보기</button></div>`;
        return;
      }
      const outCalls = P_.edges.filter(e => byN(P_.nodes, e.target).external && !byN(P_.nodes, e.source).external);
      const outN = outCalls.reduce((s, e) => s + e.calls, 0);
      $('mpSum').textContent = `서비스 ${P_.nodes.length}개 · 회사 밖 호출 ${outN ? `${fmtInt(outN)}회(${[...new Set(outCalls.map(e => nameOf(byN(P_.nodes, e.target))))].join(', ')})` : '없음'}${data.limited ? ` · 요청이 많아 최근 ${fmtInt(data.limit)}건${MS.route ? ' 중 이 주소를 거친 요청' : ''}으로 그림` : ''}`;
      body.innerHTML = `<div id="mpFlow"></div><div class="mp-wrap"><div class="mp-flow" aria-hidden="true">요청 흐름 →</div><div class="mp-map" id="map" role="group" aria-label="서비스 지도"></div></div>
        ${legendHtml(P_)}
        <div class="mp-side" id="mpSide" aria-live="polite">${sideHtml(P_)}</div>
        ${tableHtml(P_)}`;
      onResize(box(), redraw);
      redraw();
      showFlow();
    };
    let seq = 0;  // 주소·기간을 빠르게 바꾸면 늦게 온 앞 응답이 뒤 응답을 덮지 않게
    const load = async () => {
      const mine = ++seq;
      P_ = null;
      if ($('mpFlowBtn')) $('mpFlowBtn').disabled = true;
      $('mpBody').innerHTML = loadingHtml();
      const span = MAP_RANGES.find(([k]) => k === MS.range)[2], now = Date.now() * 1000;
      const p = new URLSearchParams({from: rangeFrom(span, now), to: String(Math.round(now))});
      if (MS.route) p.set('route', MS.route);
      if (MS.route && MS.rnode) p.set('node', MS.rnode);
      const win = [p.get('from'), p.get('to')];
      const d = await api(`/api/service-map?${p}`).catch(err => { if (mine === seq) throw err; });  // 늦게 실패한 앞 요청은 새 지도를 덮지 않는다
      if (token !== gen || mine !== seq) return;
      data = d;
      MS.win = win;
      MS.limit = d.limited ? d.limit : null;
      await render(mine);
    };
    const fail = err => { if (token === gen) $('mpBody').innerHTML = errorHtml(err); };
    await load().catch(fail);
    // depmap 은 따로 도는 프로세스라 지도를 다 그린 뒤 한 번만 묻는다. 꺼져 있거나 실패하면 아무것도 표시하지 않는다
    if (!FIX && token === gen) fetch('/api/deps/overview').then(r => (r.ok ? r.json() : null)).then(o => {
      if (token !== gen) return;
      DEPS = new Map(asList(o && o.projects).flatMap(p => asList(p.services).map(s => [s, p])));
      if (!DEPS.size || !P_) return;  // 그리는 중이면 그 그리기가 DEPS 를 읽는다
      redraw();
      if ($('mpSide')) $('mpSide').innerHTML = sideHtml(P_);
    }).catch(() => {});
    const select = name => {
      MS.sel = MS.sel === name ? null : name;
      toHash();
      box().querySelectorAll('.mp-card').forEach(c => { const on = c.dataset.n === MS.sel; c.classList.toggle('sel', on); c.setAttribute('aria-pressed', String(on)); });
      $('mpSide').innerHTML = sideHtml(P_);
      if (MS.sel) $('mpSide').scrollIntoView({block: 'nearest', behavior: matchMedia('(prefers-reduced-motion: reduce)').matches ? 'auto' : 'smooth'});
    };
    // view 는 모든 탭이 같이 쓴다. 다른 탭으로 옮긴 뒤 남은 처리기는 아무것도 하지 않는다(Esc 가 주소를 #/map 으로 바꾸던 문제)
    view.onclick = e => {
      if (token !== gen) return;
      const t = e.target;
      const rg = t.closest('[data-mrange]');
      if (rg) { MS.range = rg.dataset.mrange; view.querySelectorAll('[data-mrange]').forEach(b => b.setAttribute('aria-pressed', String(b === rg))); toHash(); load().catch(fail); return; }
      if (t.closest('[data-act=mptests]')) { MS.tests = true; $('mpTests').checked = false; render().catch(fail); return; }
      const rt = t.closest('[data-route]');
      if (rt || t.closest('[data-act=mproute-clear]')) {
        const same = rt && MS.route === rt.dataset.route && (!MS.rnode || MS.rnode === MS.sel);
        MS.route = rt && !same ? rt.dataset.route : null;
        MS.rnode = MS.route ? MS.sel : null;
        MS.flow = -1;
        const bar = view.querySelector('.mp-bar');
        if (bar) bar.outerHTML = barHtml();
        toHash();
        load().catch(fail);
        return;
      }
      const fa = t.closest('[data-act^=mpflow], [data-flow]');
      if (fa && P_) {
        const n = flowSteps(P_).length, act = fa.dataset.act;
        MS.flow = fa.dataset.flow != null ? +fa.dataset.flow : act === 'mpflow' ? (MS.flow >= 0 ? -1 : 0) : act === 'mpflow-close' ? -1
          : Math.min(Math.max(MS.flow + (act === 'mpflow-next' ? 1 : -1), 0), n - 1);
        showFlow();
        return;
      }
      const card = t.closest('.mp-card');
      if (card) { select(card.dataset.n); return; }
      const go = t.closest('[data-go]');
      if (go) { if (P_.nodes.some(n => n.name === go.dataset.go)) select(go.dataset.go); return; }
      const ls = t.closest('[data-list]');
      if (ls && typeof LF === 'object') { e.preventDefault(); LF.service = ls.dataset.list; LF.bin = null; location.hash = '#/traces'; }
    };
    view.onchange = e => { if (token !== gen) return; if (e.target.id === 'mpTests') { MS.tests = !e.target.checked; render().catch(fail); } };
    view.onkeydown = e => {
      if (token !== gen) return;
      if (MS.flow >= 0 && P_ && flowSteps(P_).length && (e.key === 'ArrowLeft' || e.key === 'ArrowRight')
          && e.target.closest('#mpFlow, #map, #mpFlowBtn')) {
        e.preventDefault();
        MS.flow = Math.min(Math.max(MS.flow + (e.key === 'ArrowRight' ? 1 : -1), 0), flowSteps(P_).length - 1);
        showFlow();
        return;
      }
      if (e.key === 'Escape' && MS.flow >= 0) { MS.flow = -1; showFlow(); return; }
      if (e.key === 'Escape' && MS.sel) select(MS.sel);
    };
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
        focus(b, P_, flowSet(P_)); // 대표 흐름을 보는 중이면 그 단계 강조로 돌아간다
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
