/* 패키지 의존성. app.js 다음에 읽혀 ROUTES.deps 를 덮어쓴다.
   데이터는 /api/deps/* (analyzer 가 따로 도는 depmap 에 그대로 넘긴다). 응답 모양은 depmap/web/CONTRACT.md.
   그래프는 depmap 의 graph.js 를 /deps-assets 에서 그대로 쓰고, d3 와 함께 이 탭을 처음 열 때만 읽는다.
   app.js 의 공용 함수(api, ApiError, esc, crumb, view, gen, FIX, loadingHtml, errorHtml, fmtInt, fmtTime, asList)를 쓴다. */
'use strict';
(() => {
  const DS = {project: null, pkg: null, mode: 'all', depth: 1, list: 'findings', shown: 30};
  const LIST_PAGE = 30;
  // 공지 등급 0-4. 1 은 LOW 이거나 등급이 적혀 있지 않은 공지
  const SEV = ['공지 없음', 'LOW·미상', 'MODERATE', 'HIGH', 'CRITICAL'];
  const RANK = {LOW: 1, MODERATE: 2, MEDIUM: 2, HIGH: 3, CRITICAL: 4};
  const rankOf = s => RANK[String(s || '').toUpperCase()] || 1;
  const sevTag = (r, text) => `<span class="dp-sev"><i style="background:var(--sev-${r})"></i>${esc(text || SEV[r])}</span>`;
  const enc = encodeURIComponent;
  // 탭을 떠나면 걸린 요청을 끊는다. depmap 이 멈춰 있으면 최대 30초씩 브라우저 연결 칸을 잡아 다른 탭 요청이 줄을 선다
  let ctl = new AbortController();
  const dapi = (p, signal) => api(`/api/deps/${p}`, undefined, signal || ctl.signal);
  const osvLink = id => `<a href="https://osv.dev/vulnerability/${enc(id)}" target="_blank" rel="noopener">${esc(id)}</a>`;

  let projects = [], findings = [], vulnerable = [];
  let G = null, gdata = {nodes: [], edges: []}, focus = null, gseq = 0, pseq = 0;

  /* ---------- 그래프 파일: 이 탭을 처음 열 때 순서대로 읽는다(d3 모듈끼리 의존해 순서가 중요) ---------- */
  const LIB = ['dispatch', 'quadtree', 'timer', 'force', 'selection', 'color', 'interpolate', 'ease', 'transition', 'drag', 'zoom']
    .map(m => `/deps-assets/vendor/d3-${m}.min.js`).concat('/deps-assets/graph.js');
  let libP = null;
  const addScript = src => new Promise((ok, no) => {
    const s = document.createElement('script');
    s.src = src; s.onload = ok; s.onerror = () => no(new Error(src));
    document.head.appendChild(s);
  });
  function loadLib() {
    if (!libP) libP = LIB.reduce((p, src) => p.then(() => addScript(src)), Promise.resolve()).catch(e => { libP = null; throw e; });
    return libP;
  }

  /* ---------- 상태 화면 ---------- */
  const box = (cls, title, body) => `<div class="state ${cls}" role="status"><b>${esc(title)}</b><p>${body}</p><button class="btn" data-act="retry">다시 시도</button></div>`;
  function depsErr(e) {
    if (e instanceof ApiError && e.message === 'HTTP 504') {
      return box('wait', 'depmap 이 제때 답하지 않았습니다', '30초 안에 응답이 오지 않았습니다. 잠시 뒤 다시 시도하세요.');
    }
    if (e instanceof ApiError && e.kind === 'store') {
      return box('err', 'depmap 서버에 연결할 수 없습니다', `패키지 의존성 자료는 Tracer 와 따로 도는 depmap 서버(analyzer 의 <code>DEPMAP_URL</code>, 기본 127.0.0.1:8110)가 줍니다. 꺼져 있으면 저장소에서 <code>depmap/scripts/run.sh</code> 로 띄운 뒤 다시 시도하세요. 다른 탭은 그대로 쓸 수 있습니다.`);
    }
    return errorHtml(e);
  }

  function toHash() {
    const p = new URLSearchParams();
    if (DS.project) p.set('project', DS.project);
    if (DS.pkg) p.set('pkg', DS.pkg);
    if (DS.mode === 'focus') p.set('mode', 'focus');
    if (DS.depth !== 1) p.set('depth', String(DS.depth));
    const u = new URL(location.href);
    u.hash = `#/deps?${p}`;
    history.replaceState(null, '', u.pathname + u.search + u.hash);
  }

  ROUTES.deps = async (r, token) => {
    crumb(['패키지 의존성']);
    dropGraph();
    ctl.abort(); ctl = new AbortController();
    gseq++; pseq++; gdata = {nodes: [], edges: []};  // 지난번 그래프·늦은 응답을 남기지 않는다. 가운데 패키지(focus)는 depmap 처럼 남긴다(「다시 시도」로 다시 그릴 때도)
    DS.project = r.q.get('project');
    DS.pkg = r.q.get('pkg');
    DS.mode = r.q.get('mode') === 'focus' ? 'focus' : 'all';
    DS.depth = Math.min(3, Math.max(1, parseInt(r.q.get('depth'), 10) || 1));
    if (FIX) { view.innerHTML = `<div class="pad">${box('', '고정 데이터에는 패키지 의존성 자료가 없습니다', '분석 서버에 붙은 화면에서 보세요.')}</div>`; return; }
    view.innerHTML = `<div class="pad">${loadingHtml()}</div>`;
    let ov, st;
    try { [ov, st] = await Promise.all([dapi('overview'), dapi('status').catch(() => null)]); } catch (e) {
      if (token === gen) view.innerHTML = `<div class="pad">${depsErr(e)}</div>`;
      return;
    }
    if (token !== gen) return;
    projects = asList(ov, 'projects');
    if (!projects.length) { view.innerHTML = `<div class="pad">${box('', '분석한 프로젝트가 없습니다', 'depmap 설정(projects.toml)에 프로젝트를 넣고 depmap 을 다시 띄우세요.')}</div>`; return; }
    if (!projects.some(p => p.id === DS.project)) DS.project = projects[0].id;
    view.innerHTML = layoutHtml(st);
    renderProject();
    bind(token);
    toHash();
    loadLists(token);
    draw(token);
    if (DS.pkg) loadDetail(token);
  };

  /* ---------- 틀 ---------- */
  const day = iso => (iso ? String(iso).slice(0, 10) : '—');
  const at = iso => { const t = Date.parse(iso); return isNaN(t) ? '—' : fmtTime(t * 1000, true).slice(0, -3); };
  function layoutHtml(st) {
    const osv = st && st.osv;
    return `<div class="pad dp">
      <div class="chips dp-bar">
        <select id="dpProj" aria-label="프로젝트">${projects.map(p => `<option value="${esc(p.id)}"${p.id === DS.project ? ' selected' : ''}>${esc(p.label || p.id)}</option>`).join('')}</select>
        <form id="dpSearch" class="dp-search" role="search"><input type="search" id="dpQ" placeholder="패키지 이름으로 찾기" aria-label="패키지 이름으로 찾기" autocomplete="off" spellcheck="false"></form>
        <span class="sp"></span>
        ${st ? `<span class="mute" title="보안 공지는 OSV 자료를 받아 둔 것입니다">OSV 공지 자료 ${esc(day(osv && (osv.latest || osv.modified)))} 기준 · ${esc(at(st.refreshed_at))} 에 다시 읽음</span>` : ''}
        ${osv && osv.stale && osv.age_days != null ? `<span class="tag ex" title="가장 최근 공지가 ${esc(osv.latest)} 것입니다. ${esc(osv.stale_days)}일이 지나면 표시합니다">${esc(osv.age_days)}일 지난 자료</span>` : ''}
        ${osv && osv.last_error ? `<span class="tag ex" title="${esc(at(osv.checked_at))} · ${esc(osv.last_error)}">자료 받기 실패</span>` : ''}
      </div>
      <div class="dp-res" id="dpRes" hidden></div>
      <div class="kpis k5" id="dpKpis"></div>
      <p class="note dp-note">함께 올릴 버전 계산(depmap 의 「묶음 계산」)은 이 탭에 아직 없습니다. depmap 자체 화면에서 쓸 수 있습니다.</p>
      <div class="dp-main">
        <section class="dp-gbox" aria-label="의존성 그래프">
          <div class="dp-gbar">
            <span class="seg" id="dpMode" role="group" aria-label="그래프 범위"><button type="button" data-mode="all">전체</button><button type="button" data-mode="focus">주변</button></span>
            <b id="dpFocus">그래프</b>
            <span class="seg" id="dpDepth" role="group" aria-label="몇 단계까지 볼까">${[1, 2, 3].map(d => `<button type="button" data-depth="${d}" aria-pressed="${d === DS.depth}">${d}단계</button>`).join('')}</span>
            <span class="mute" id="dpInfo"></span>
            <span class="sp"></span>
            <button type="button" class="btn" id="dpFit" disabled>전체 보기</button>
          </div>
          <div class="dp-graph" id="dpGraph"><div class="dp-msg" id="dpMsg"></div></div>
          <div class="dp-legend" aria-label="읽는 법">
            ${[4, 3, 2, 1, 0].map(r => `<span><i class="dp-dot" style="background:var(--sev-${r})"></i>${esc(SEV[r])}</span>`).join('')}
            <span><i class="dp-dot new"></i>새 공지</span><span><i class="dp-dot direct"></i>직접 의존</span>
            <span><i class="dp-dot" style="background:var(--kind-root)"></i>우리 프로젝트</span><span><i class="dp-dot dev"></i>개발용(흐림)</span>
            <span>점 누르기: 자세히 · 두 번 누르기: 이웃 펼치기 · 끌기·휠: 이동·확대</span>
          </div>
        </section>
        <aside class="box dp-side" id="dpSide" aria-label="패키지 자세히" aria-live="polite"><p class="mute">그래프의 점이나 목록의 패키지를 고르면 버전·요구 관계·import 위치·보안 공지가 여기에 나옵니다.</p></aside>
      </div>
      <section class="dp-lists">
        <div class="vtabs" role="tablist" id="dpTabs"></div>
        <div id="dpList">${loadingHtml()}</div>
      </section>
    </div>`;
  }

  function renderProject() {
    const p = projects.find(x => x.id === DS.project) || {};
    const mis = asList(p.mismatched);
    $('dpKpis').innerHTML = `
      <div class="kpi"><span>패키지</span><b>${esc(fmtInt(p.packages))}</b><small class="n">실행용 ${esc(fmtInt(p.runtime))}</small>
        ${mis.length ? `<small class="n" title="${esc(mis.join(', '))}">설치 버전이 잠금 파일과 다름 ${esc(fmtInt(mis.length))}개</small>` : ''}</div>
      <div class="kpi"><span>공지 있는 패키지</span><b>${esc(fmtInt(p.vulnerable))}</b></div>
      <div class="kpi"><span>보안 공지</span><b>${esc(fmtInt(p.findings))}</b><small class="n">CVE·GHSA 등, 같은 공지의 다른 ID 는 한 건</small></div>
      <div class="kpi"><span>새 공지</span><b>${esc(fmtInt(p.new_findings))}</b><small class="n">${p.baseline ? '처음 읽은 실행이라 비교할 이전 기록이 없음' : '지난 실행 뒤 새로 생긴 공지'}</small></div>
      <div class="kpi"><span>기준 커밋</span><b class="mono dp-commit">${esc(p.commit || '—')}</b><small class="n">${esc(p.ref || '')}</small></div>`;
  }

  /* ---------- 이벤트 ---------- */
  function bind(token) {
    $('dpProj').onchange = e => {
      DS.project = e.target.value; DS.shown = LIST_PAGE;
      dropGraph(); gdata = {nodes: [], edges: []}; gseq++;  // depmap 처럼 가운데 패키지는 프로젝트를 바꿔도 남긴다
      $('dpGraph').innerHTML = '<div class="dp-msg" id="dpMsg"></div>';
      $('dpFocus').textContent = '그래프'; $('dpFit').disabled = true; info();
      renderProject(); toHash(); loadLists(token);
      draw(token);
      if (DS.pkg) loadDetail(token);
    };
    let timer = 0, qseq = 0, qctl = null;
    const search = async exact => {
      const q = $('dpQ').value.trim(), my = ++qseq, res = $('dpRes');
      if (qctl) qctl.abort();  // 앞 검색어 요청은 끊는다
      qctl = new AbortController();
      if (!q) { res.hidden = true; return; }
      let rows;
      try { rows = asList(await dapi(`search?q=${enc(q)}`, AbortSignal.any ? AbortSignal.any([ctl.signal, qctl.signal]) : qctl.signal)); } catch (e) { if (token === gen && my === qseq) { res.hidden = false; res.innerHTML = depsErr(e); } return; }
      if (token !== gen || my !== qseq) return;
      const norm = x => x.toLowerCase().replace(/[-_.]+/g, '-');  // depmap 은 이름을 PEP 503 식(_ . → -)으로 돌려준다
      const hit = exact && rows.find(x => norm(x.name) === norm(q));
      if (hit) { res.hidden = true; selectPkg(hit.name, token); return; }
      res.hidden = false;
      res.innerHTML = rows.length ? rows.map(x => {
        const here = asList(x.projects).includes(DS.project);
        return `<button type="button" data-pkg="${esc(x.name)}"${here ? '' : ' class="off" title="지금 고른 프로젝트에는 없음"'}>${esc(x.name)}${x.severity ? sevTag(x.severity) : ''}${here ? '' : '<small>다른 프로젝트</small>'}</button>`;
      }).join('') : `<span class="mute">「${esc(q)}」 와 이름이 맞는 패키지가 없습니다</span>`;
    };
    $('dpQ').oninput = () => { clearTimeout(timer); timer = setTimeout(() => search(false), 200); };
    $('dpSearch').onsubmit = e => { e.preventDefault(); clearTimeout(timer); search(true); };
    $('dpDepth').onclick = e => {
      const b = e.target.closest('button[data-depth]');
      if (!b || +b.dataset.depth === DS.depth) return;
      DS.depth = +b.dataset.depth;
      toHash();
      draw(token);
    };
    $('dpMode').onclick = e => {
      const b = e.target.closest('button[data-mode]');
      if (!b || b.dataset.mode === DS.mode) return;
      DS.mode = b.dataset.mode;
      toHash();
      draw(token);
    };
    $('dpFit').onclick = () => G && G.fit();
    $('dpTabs').onclick = e => { const b = e.target.closest('button[data-list]'); if (b) { DS.list = b.dataset.list; DS.shown = LIST_PAGE; renderLists(); } };
    view.onclick = e => {
      if (token !== gen) return;  // 다른 탭에 남은 핸들러: 그 화면의 data-more(긴 글 펼치기) 등과 겹치지 않게
      const t = e.target.closest('[data-pkg]');
      if (t) { if (t.closest('#dpRes')) $('dpRes').hidden = true; selectPkg(t.dataset.pkg, token); return; }
      const r = e.target.closest('[data-rel-more]');
      if (r) {
        const open = r.getAttribute('aria-expanded') !== 'true';
        r.previousElementSibling.querySelectorAll('li.dp-x').forEach(li => { li.hidden = !open; });
        r.setAttribute('aria-expanded', String(open));
        r.textContent = open ? '접기' : r.dataset.relMore;
        return;
      }
      if (e.target.closest('[data-more]')) { DS.shown += LIST_PAGE; renderLists(); }
    };
  }

  /* ---------- 패키지 고르기 ---------- */
  // depmap 화면과 같다: 그래프에 있으면 선택만, 주변 보기에서 그래프에 없는 패키지를 고르면 그 패키지를 가운데 두고 다시 그린다
  function selectPkg(name, token, fromGraph) {
    DS.pkg = name || null;
    toHash();
    if (!fromGraph) {
      const n = name && gdata.nodes.find(x => x.name === name);
      if (n && G) G.select(n.id); else if (name && DS.mode === 'focus') loadGraph(name, token);
    }
    loadDetail(token);
  }

  /* ---------- 그래프 ---------- */
  const msg = html => { const m = $('dpMsg'); if (m) { m.innerHTML = html; m.hidden = !html; } };
  function dropGraph() { if (G) { G.destroy(); G = null; } }
  function makeGraph(token) {
    G = window.DepGraph.create($('dpGraph'), {
      onSelect: id => selectPkg(id ? nameOf(id) : null, token, true),
      onHover: id => info(id),
      onExpand: id => expand(nameOf(id), token),
    });
  }
  const nameOf = id => (gdata.nodes.find(n => n.id === id) || {name: String(id).replace(/@[^@]*$/, '')}).name;
  function info(id, text) {
    const el = $('dpInfo');
    if (!el) return;
    const n = id && gdata.nodes.find(x => x.id === id);
    el.textContent = text || (n ? `${n.name} ${n.version} · ${n.findings ? `공지 ${fmtInt(n.findings)}건, ${SEV[n.severity]}` : '공지 없음'}`
      : gdata.nodes.length ? `점 ${fmtInt(gdata.nodes.length)}개 · 선 ${fmtInt(gdata.edges.length)}개` : '');
  }
  function drawData(fit) {
    G.setData(gdata);
    const sel = DS.pkg && gdata.nodes.find(n => n.name === DS.pkg);
    G.select(sel ? sel.id : null);
    if (fit) G.fit();
    info();
  }

  // 전체: 프로젝트 전체 그래프. 주변: 고른 패키지에서 DS.depth 단계까지(단계 버튼은 주변에서만)
  function draw(token) {
    $('dpMode').querySelectorAll('button').forEach(b => b.setAttribute('aria-pressed', String(b.dataset.mode === DS.mode)));
    $('dpDepth').querySelectorAll('button').forEach(b => { b.disabled = DS.mode !== 'focus'; b.setAttribute('aria-pressed', String(DS.mode === 'focus' && +b.dataset.depth === DS.depth)); });
    if (DS.mode === 'all') { loadGraph(null, token); return; }
    const center = DS.pkg || focus;  // 빈 곳을 눌러 고른 것이 풀려도 지금 가운데 패키지로 다시 그린다(depmap 의 state.focus 와 같음)
    if (center) { loadGraph(center, token); return; }
    gseq++; focus = null; gdata = {nodes: [], edges: []};
    if (G) G.setData(gdata);
    $('dpFocus').textContent = '주변'; $('dpFit').disabled = true; info();
    msg('<p class="mute">가운데 둘 패키지를 먼저 고르세요. 검색이나 아래 목록에서 고르면 그 주변만 그립니다.</p>');
  }

  async function loadGraph(name, token) {
    const my = ++gseq;
    if (name) focus = name;  // 전체 그래프를 그려도 마지막 가운데 패키지는 기억한다
    $('dpFocus').textContent = name ? `${name} 주변` : '전체 의존성';
    msg(loadingHtml('그래프를 불러오는 중'));
    let d;
    try {
      [d] = await Promise.all([dapi(name ? `graph/${enc(DS.project)}?focus=${enc(name)}&depth=${DS.depth}` : `graph/${enc(DS.project)}`), loadLib()]);
    } catch (e) {
      if (token !== gen || my !== gseq) return;
      if (e instanceof ApiError && e.kind === 'notfound') msg(`<p class="mute">이 프로젝트에는 <b>${esc(name)}</b> 가 없습니다.</p>`);
      else if (e instanceof ApiError) msg(depsErr(e));
      else msg(`<p class="mute">그래프 그리기 파일(/deps-assets)을 읽지 못했습니다. 자세히·목록은 그대로 쓸 수 있습니다.</p>`);
      return;
    }
    if (token !== gen || my !== gseq) return;
    gdata = {nodes: asList(d && d.nodes), edges: asList(d && d.edges)};
    msg('');
    if (!G) makeGraph(token);
    $('dpFit').disabled = false;
    drawData(!name);
  }

  // 두 번 누른 점의 1단계 이웃을 지금 그래프에 더한다(depmap 화면과 같은 동작)
  async function expand(name, token) {
    const my = gseq;  // 기다리는 사이 다른 패키지를 그렸으면 이웃을 붙이지 않는다
    let add;
    try { add = await dapi(`graph/${enc(DS.project)}?focus=${enc(name)}&depth=1`); } catch (e) { if (token === gen && my === gseq) info(null, `${name} 이웃을 불러오지 못했습니다`); return; }
    if (token !== gen || my !== gseq || !G) return;
    const ids = new Set(gdata.nodes.map(n => n.id)), ek = e => `${e.source}\u0000${e.target}`, eks = new Set(gdata.edges.map(ek));
    const nodes = gdata.nodes.concat(asList(add.nodes).filter(n => !ids.has(n.id)));
    const added = nodes.length - gdata.nodes.length;
    gdata = {nodes, edges: gdata.edges.concat(asList(add.edges).filter(e => !eks.has(ek(e))))};
    drawData(false);
    info(null, added ? `${name} 이웃 ${fmtInt(added)}개를 더했습니다` : `${name} 이웃은 이미 모두 보입니다`);
  }

  // graph.js 는 색을 만들 때 읽으므로 테마가 바뀌면 다시 만든다
  matchMedia('(prefers-color-scheme: dark)').addEventListener('change', () => {
    if (!G) return;
    dropGraph();
    makeGraph(gen);
    drawData(true);
  });
  window.addEventListener('hashchange', () => { if (parseHash().name !== 'deps') { dropGraph(); ctl.abort(); } });

  /* ---------- 패키지 자세히 ---------- */
  async function loadDetail(token) {
    const side = $('dpSide'), name = DS.pkg, my = ++pseq;
    if (!name) { side.innerHTML = '<p class="mute">그래프의 점이나 목록의 패키지를 고르면 버전·요구 관계·import 위치·보안 공지가 여기에 나옵니다.</p>'; return; }
    side.innerHTML = loadingHtml(`${name} 정보를 불러오는 중`);
    let d;
    try { d = await dapi(`package/${enc(name)}`); } catch (e) {
      if (token !== gen || my !== pseq) return;
      side.innerHTML = e instanceof ApiError && e.kind === 'notfound' ? `<p class="mute"><b>${esc(name)}</b> 는 어느 프로젝트에도 없습니다.</p>` : depsErr(e);
      return;
    }
    if (token !== gen || my !== pseq) return;
    side.innerHTML = detailHtml(d);
  }

  const REL_MAX = 15;
  function relList(items, none) {
    if (!items.length) return `<p class="mute">${esc(none)}</p>`;
    const row = n => `<li><i class="dp-dot" style="background:var(--sev-${n.severity || 0})"></i>${n.kind === 'root'
      ? '<span class="mute">우리 프로젝트</span>' : `<button type="button" class="lnk" data-pkg="${esc(n.name)}">${esc(n.name)}</button>`}
      <span class="mono mute">${esc(n.version || '')}</span>${[['조건', n.marker], ['extra', n.extra], ['그룹', n.group]].filter(([, v]) => v).map(([k, v]) => `<span class="chip" title="${esc(k)}">${esc(k)} ${esc(v)}</span>`).join('')}${n.linux === false ? '<span class="chip">다른 OS 전용</span>' : ''}</li>`;
    const more = items.length - REL_MAX;
    // 넘치는 줄은 같은 목록 안에 숨겨 두고, 펼치면 목록 끝에 이어 붙는다(버튼은 늘 목록 아래)
    const lab = `${fmtInt(more)}개 더 보기`;
    return `<ul class="dp-rel">${items.map((n, i) => i < REL_MAX ? row(n) : row(n).replace('<li>', '<li class="dp-x" hidden>')).join('')}</ul>${more > 0 ? `<button type="button" class="lnk dp-more" data-rel-more="${esc(lab)}" aria-expanded="false">${esc(lab)}</button>` : ''}`;
  }
  function findingHtml(f) {
    const [id, ...alias] = asList(f.ids);
    return `<div class="dp-f">
      <div class="dp-fh">${sevTag(rankOf(f.severity), f.severity || '등급 미상')}${id ? osvLink(id) : ''}${alias.map(a => `<span class="mono mute">${esc(a)}</span>`).join('')}${f.new ? '<span class="st ok">새 공지</span>' : ''}${f.malicious ? '<span class="st bad">악성 패키지</span>' : ''}</div>
      ${f.summary ? `<p>${esc(f.summary)}</p>` : ''}
      <div class="mute">${f.fixed ? `수정 버전 <b class="mono">${esc(f.fixed)}</b>` : '수정 버전 없음'}${f.version ? ` · 지금 ${esc(f.version)}` : ''}</div></div>`;
  }
  function detailHtml(d) {
    const u = asList(d.usages).find(x => x.project === DS.project);
    const others = asList(d.usages).filter(x => x.project !== DS.project);
    const otherHtml = others.length ? `<h4>다른 프로젝트에서도 씀</h4><ul class="dp-rel">${others.map(o => `<li>${esc(o.label || o.project)} <span class="mono mute">${esc(asList(o.versions).map(v => v.version).join(', '))}</span></li>`).join('')}</ul>` : '';
    if (!u) return `<div class="dp-dh"><b>${esc(d.name)}</b></div><p class="mute">지금 고른 프로젝트에서는 쓰지 않습니다.</p>${otherHtml}`;
    const versions = asList(u.versions).map(v => v.version);
    const top = asList(u.versions)[0] || {};
    const kind = top.kind === 'root' ? '우리 프로젝트' : top.kind === 'direct' ? '직접 의존' : '간접 의존';
    const scope = u.scope === 'runtime' ? '실행용' : u.scope === 'dev' ? '개발용' : '리눅스에 설치 안 됨';
    const fs = [...asList(u.findings)].sort((a, b) => rankOf(b.severity) - rankOf(a.severity) || String(b.modified).localeCompare(String(a.modified)));
    const installed = u.installed == null ? '<span class="mute">설치돼 있지 않거나 확인할 수 없음</span>'
      : `<span class="mono">${esc(u.installed)}</span>${versions.includes(u.installed) ? '' : ' <span class="st">잠금 버전과 다름</span>'}`;
    return `<div class="dp-dh"><b>${esc(d.name)}</b><span class="mono">${esc(versions.join(', '))}</span></div>
      <div class="mute">${esc(kind)} · ${esc(scope)} · ${esc(u.label || u.project)}</div>
      <table class="attrs"><tbody>
        <tr><td>우리 고정</td><td>${u.constraint ? `<span class="mono">${esc(u.constraint)}</span>${u.constraint_group ? ` <span class="mute">(그룹 ${esc(u.constraint_group)})</span>` : ''}` : '<span class="mute">직접 지정 없음</span>'}</td></tr>
        <tr><td>잠금 버전</td><td class="mono">${esc(versions.join(', ') || '—')}</td></tr>
        <tr><td>설치 환경</td><td>${installed}</td></tr>
        <tr><td>권장 목표</td><td>${u.suggested_target ? `<span class="mono">${esc(u.suggested_target)}</span><div class="mute">공지의 수정 버전 중 가장 높은 것</div>` : '<span class="mute">없음</span>'}</td></tr>
      </tbody></table>
      <h4>이 패키지를 요구하는 것 <span class="mute">${esc(fmtInt(asList(u.parents).length))}</span></h4>${relList(asList(u.parents), '요구하는 패키지가 없습니다.')}
      <h4>이 패키지가 요구하는 것 <span class="mute">${esc(fmtInt(asList(u.children).length))}</span></h4>${relList(asList(u.children), '요구하는 패키지가 없습니다.')}
      <h4>코드에서 import 하는 곳 <span class="mute">${esc(fmtInt(asList(u.imports).length))}</span></h4>
      ${asList(u.imports).length ? `<ul class="dp-imp">${asList(u.imports).map(i => `<li class="mono" title="import ${esc(i.module)}">${esc(i.path)}<span class="mute">:${esc(i.line)}</span></li>`).join('')}</ul>` : '<p class="mute">우리 코드에서 직접 import 하지 않습니다.</p>'}
      <h4>보안 공지 <span class="mute">${esc(fmtInt(fs.length))}</span></h4>
      ${u.unfixed ? `<p class="mute">수정 버전이 없는 공지 ${esc(fmtInt(u.unfixed))}건</p>` : ''}
      ${fs.length ? fs.map(findingHtml).join('') : '<p class="mute">이 버전에 알려진 공지가 없습니다.</p>'}
      ${otherHtml}`;
  }

  /* ---------- 공지 목록 · 공지 있는 패키지 ---------- */
  async function loadLists(token) {
    const project = DS.project;
    $('dpList').innerHTML = loadingHtml();
    let f;
    try { f = await dapi(`findings/${enc(project)}`); } catch (e) {
      if (token === gen && project === DS.project) $('dpList').innerHTML = depsErr(e);
      return;
    }
    if (token !== gen || project !== DS.project) return;
    findings = asList(f);
    vulnerable = byPackage(findings);
    renderLists();
  }
  // 공지 있는 패키지: 이 프로젝트 공지만 패키지별로 묶는다(/api/vulnerable 은 모든 프로젝트를 더한 값이라 쓰지 않는다)
  function byPackage(fs) {
    const m = new Map();
    for (const f of fs) {
      const r = m.get(f.name) || {name: f.name, versions: new Set(), findings: 0, severity: 0, new: 0, fixed: new Set(), runtime: false};
      r.versions.add(f.version); r.findings += 1; r.new += f.new ? 1 : 0; r.runtime = r.runtime || f.runtime !== false;
      r.severity = Math.max(r.severity, f.severity_rank ?? rankOf(f.severity));
      if (f.fixed) r.fixed.add(f.fixed);
      m.set(f.name, r);
    }
    return [...m.values()].sort((a, b) => b.severity - a.severity || b.findings - a.findings || a.name.localeCompare(b.name));
  }
  function renderLists() {
    $('dpTabs').innerHTML = [['findings', '보안 공지', findings.length], ['vulnerable', '공지 있는 패키지', vulnerable.length]]
      .map(([k, l, n]) => `<button type="button" role="tab" data-list="${k}" aria-selected="${DS.list === k}">${esc(l)} <span class="mute">${esc(fmtInt(n))}</span></button>`).join('');
    const el = $('dpList');
    if (DS.list === 'vulnerable') {
      el.innerHTML = vulnerable.length ? `<div class="scroll"><table class="dp-tbl"><thead><tr><th>패키지</th><th>지금 버전</th><th>가장 높은 등급</th><th class="num">공지</th><th class="num">새 공지</th><th>수정된 버전</th></tr></thead><tbody>
        ${vulnerable.map(x => `<tr><td><button type="button" class="lnk" data-pkg="${esc(x.name)}">${esc(x.name)}</button>${x.runtime ? '' : ' <span class="chip">개발용</span>'}</td>
          <td class="mono">${esc([...x.versions].join(', '))}</td><td>${sevTag(x.severity)}</td><td class="num">${esc(fmtInt(x.findings))}</td><td class="num">${esc(fmtInt(x.new))}</td>
          <td class="mono dp-fixed">${esc([...x.fixed].sort((a, b) => String(a).localeCompare(String(b), undefined, {numeric: true})).join(', ') || '없음')}</td></tr>`).join('')}</tbody></table></div>`
        : '<p class="mute dp-empty">이 프로젝트에는 공지가 있는 패키지가 없습니다.</p>';
      return;
    }
    if (!findings.length) { el.innerHTML = '<p class="mute dp-empty">이 프로젝트에는 보안 공지가 없습니다.</p>'; return; }
    const rows = findings.slice(0, DS.shown);
    el.innerHTML = `<div class="scroll"><table class="dp-tbl"><thead><tr><th>등급</th><th>패키지</th><th>공지 ID</th><th>내용</th><th>수정 버전</th><th>공지 수정일</th></tr></thead><tbody>
      ${rows.map(f => {
        const [id, ...alias] = asList(f.ids);
        return `<tr><td>${sevTag(f.severity_rank ?? rankOf(f.severity), f.severity || '등급 미상')}</td>
          <td><button type="button" class="lnk" data-pkg="${esc(f.name)}">${esc(f.name)}</button> <span class="mono mute">${esc(f.version)}</span>${f.runtime === false ? ' <span class="chip">개발용</span>' : ''}</td>
          <td class="dp-ids">${id ? osvLink(id) : ''}${alias.map(a => `<div class="mono mute">${esc(a)}</div>`).join('')}</td>
          <td>${esc(f.summary || '')}${f.new ? ' <span class="st ok">새 공지</span>' : ''}${f.malicious ? ' <span class="st bad">악성 패키지</span>' : ''}</td>
          <td class="mono">${esc(f.fixed || '없음')}</td><td class="mono">${esc(day(f.modified))}</td></tr>`;
      }).join('')}</tbody></table></div>
      ${findings.length > rows.length ? `<div class="dp-moreb"><button type="button" class="btn" data-more>${esc(fmtInt(Math.min(LIST_PAGE, findings.length - rows.length)))}건 더 보기</button> <span class="mute">${esc(fmtInt(rows.length))} / ${esc(fmtInt(findings.length))}건 표시</span></div>` : ''}`;
  }

  // app.js 가 읽히면서 이미 자리만 잡은 화면을 그렸으면 다시 그린다(옛 호출은 token 이 바뀌어 그만둔다)
  if (parseHash().name === 'deps') route();
})();
