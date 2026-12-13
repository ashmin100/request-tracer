/* 정적 데모용 분석 API 대역. app.js 보다 먼저 읽힌다.
   app.js 는 그대로 두고 같은 출처의 /api/*, /healthz 요청만 가로채 data/*.json(scripts/build_site_demo.py 가 실제 분석 API 에서 뜬 기록)으로 답한다.
   기록에 없는 것은 실제 API 와 같은 모양의 빈 응답이나 404 로 답하고, 화면 위 알림 줄에 정적 데모라서 그렇다고 적는다. */
'use strict';
(() => {
  const realFetch = window.fetch.bind(window);
  const DEFAULT_BL = {baseline_window: '168', baseline_max_traces: '300'};
  const BL_KEYS = ['baseline_window', 'baseline_from_us', 'baseline_to_us', 'baseline_group', 'baseline_max_traces'];
  const files = new Map();
  const load = path => {
    if (!files.has(path)) files.set(path, realFetch(`data/${path}`).then(r => (r.ok ? r.json() : null)).catch(() => null));
    return files.get(path);
  };
  const manifest = load('manifest.json');
  const ESC = {'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'};
  const esc = v => String(v ?? '').replace(/[&<>"']/g, c => ESC[c]);
  const asList = v => (Array.isArray(v) ? v : []);

  /* ---------- 기록 재생 ----------
     요청 목록과 진행 중인 요청 한 건만 재생 시계에 맞춰 잘라 준다. 시각은 기록 그대로 두고 시계만 흐르게 한다.
     현황·오류·보안·지도 같은 집계 화면은 전체 기록 그대로다.
     빠르게 돌리면 진행 중인 요청이 1-2초 만에 끝나므로, 진행 중인 요청을 열어 보는 동안은 느리게 돈다.
     요청이 하나도 진행 중이 아니고 다음 요청까지 오래 비면 그 빈 시간을 건너뛴다. 끝에 닿으면 멈춘다(되감지 않음). */
  const SPEED = 12, WATCH_SPEED = 1; // 배속. 기록의 바쁜 구간에서 새 줄이 3-4초마다 들어오고, 진행 중인 요청을 보는 동안은 실제 속도
  const START_ROWS = 3; // 처음에 보여 줄 앞쪽 요청 수
  const SKIP_S = 5, LEAD_S = 2; // 다음 요청까지 실제 시간으로 5초 넘게 비면 2초 전으로 건너뛴다
  const EMBED = new URLSearchParams(location.search).get('embed') === '1'; // iframe 에 화면 하나로 넣을 때(embed.js). 재생 없이 전체 기록
  const RP = {rows: [], t1: 0, now: 0, state: EMBED ? 'hold' : 'play', speed: SPEED, last: 0, seen: 0, live: '', arrived: new Map(), ready: null};
  const endUs = t => t.started_us + Math.round((t.total_ms || 0) * 1000);
  const openAt = (t, now) => t.started_us <= now && endUs(t) > now;
  const pad2 = n => String(n).padStart(2, '0');
  const clock = us => { const d = new Date(us / 1000); return `${pad2(d.getMonth() + 1)}-${pad2(d.getDate())} ${pad2(d.getHours())}:${pad2(d.getMinutes())}:${pad2(d.getSeconds())}`; };
  // 지금 열어 둔 요청이 재생 시계로 진행 중이면 그 동안은 느리게 돈다
  const watching = () => {
    const x = /^#\/trace\/([0-9a-f]{32})/.exec(location.hash);
    return !!x && RP.rows.some(t => t.trace_id === x[1] && openAt(t, RP.now));
  };
  const started = () => RP.rows.filter(t => t.started_us <= RP.now).length;
  const liveIds = () => RP.rows.filter(t => openAt(t, RP.now)).map(t => t.trace_id).join();
  function restart() {
    RP.now = RP.rows.length ? RP.rows[Math.min(START_ROWS, RP.rows.length) - 1].started_us + 1e6 : RP.t1;
    RP.arrived.clear();
    RP.seen = started();
    RP.live = liveIds();
    RP.state = 'play';
    RP.last = performance.now();
  }
  RP.ready = load('traces.json').then(rows => {
    RP.rows = asList(rows).slice().sort((a, b) => a.started_us - b.started_us);
    RP.t1 = Math.max(0, ...RP.rows.map(endUs));
    if (RP.state === 'hold') RP.now = RP.t1;
    else restart();
    banner();
  });
  // 새 요청이 들어오거나 진행 중이던 요청이 끝나면 목록을 바로 다시 불러온다(5초 새로고침을 기다리지 않게).
  // app.js 의 전역(LF·gen·loadList)을 빌려 쓴다. 이름이 바뀌면 app.js 의 5초 새로고침으로만 반영된다
  function pushList() {
    if (typeof loadList !== 'function' || typeof LF === 'undefined' || typeof gen === 'undefined') return;
    if (!LF.auto || document.hidden || !/^(#\/?(traces)?(\?.*)?)?$/.test(location.hash)) return;
    loadList(gen, false);
  }
  // 시계가 움직인 뒤 새로 시작한 요청을 도착으로 적고, 시작·끝난 요청이 있으면 목록을 다시 부른다
  function settle(t) {
    const n = started(), live = liveIds();
    if (n === RP.seen && live === RP.live) return;
    RP.rows.slice(RP.seen, n).forEach(x => RP.arrived.set(x.trace_id, t));
    RP.seen = n;
    RP.live = live;
    pushList();
  }
  function tick() {
    const t = performance.now(), dt = Math.min(t - RP.last, 1000) / 1000; // 탭이 숨었다 돌아와도 한 번에 1초까지만
    RP.last = t;
    if (RP.state !== 'play' || !RP.rows.length) return;
    RP.speed = watching() ? WATCH_SPEED : SPEED;
    RP.now += dt * RP.speed * 1e6;
    const next = RP.rows.find(x => x.started_us > RP.now);
    if (next && !liveIds() && next.started_us - RP.now > SKIP_S * SPEED * 1e6) RP.now = next.started_us - LEAD_S * SPEED * 1e6;
    if (RP.now >= RP.t1) { RP.now = RP.t1; RP.state = 'done'; }
    settle(t);
    banner();
  }
  // 아직 시작 전인 요청을 직접 열면(상세 목록·링크) 시계를 그 요청의 시작으로 당겨 진행 중으로 연다.
  // 그대로 두면 목록에 없는 요청이 끝난 모습으로 열리고, 시계가 시작에 닿는 순간 화면은 그대로인데 1배속으로 묶인다
  function catchUp(id) {
    if (RP.state !== 'play' && RP.state !== 'pause') return;
    const t = RP.rows.find(x => x.trace_id === id);
    if (!t || t.started_us <= RP.now) return;
    RP.now = t.started_us;
    settle(performance.now());
    banner();
  }
  if (!EMBED) setInterval(tick, 250);

  function banner() {
    const el = document.getElementById('demoReplay');
    if (!el) return;
    const [text, btn, tip] = RP.state === 'hold' ? ['기록 재생 · 안내를 마치면 시작합니다', '', '안내 중에는 멈추고 전체 기록을 보여 줍니다']
      : RP.state === 'done' ? [`기록 재생 끝 · ${clock(RP.now)}`, '처음부터', '']
      : RP.state === 'pause' ? [`기록 재생 멈춤 · ${clock(RP.now)}`, '재생', '']
      : [`기록 재생 · ${clock(RP.now)} · ${RP.speed}배속`, '일시 정지',
        RP.speed === WATCH_SPEED ? '진행 중인 요청을 보는 동안은 느리게 재생합니다' : '요청이 없는 긴 시간은 건너뜁니다'];
    const t = el.querySelector('.rp-t'), b = el.querySelector('button');
    if (!t || !b) return;
    if (t.textContent !== text) t.textContent = text;
    el.title = tip;
    el.dataset.state = RP.state;
    b.hidden = !btn;
    if (b.textContent !== btn) { b.textContent = btn; b.setAttribute('aria-label', `기록 재생 ${btn}`); }
  }
  document.addEventListener('click', e => {
    if (!e.target.closest('#demoReplay button')) return;
    if (RP.state === 'play') RP.state = 'pause';
    else if (RP.state === 'pause') { RP.state = 'play'; RP.last = performance.now(); }
    else if (RP.state === 'done') { restart(); pushList(); }
    banner();
  });
  // 안내(tour.js)가 쓰는 손잡이: 안내 중에는 전체 기록으로 멈춰 가리킬 요소가 늘 있게 하고, 끝나면 처음부터 다시 튼다
  window.demoReplay = {
    hold() { RP.state = 'hold'; if (RP.rows.length) RP.now = RP.t1; banner(); pushList(); },
    release() { if (RP.state !== 'hold' || EMBED) return; if (RP.rows.length) restart(); else RP.state = 'play'; banner(); pushList(); },
    arrivedAt: id => RP.arrived.get(id) || 0,
  };

  // 목록 한 줄: 아직 시작 전이면 빼고, 진행 중이면 경과 시간만 둔다(원인·토큰은 끝나야 나온다)
  function replayRow(t) {
    if (t.started_us > RP.now) return null;
    if (!openAt(t, RP.now)) return t;
    return {...t, in_progress: true, total_ms: (RP.now - t.started_us) / 1000, causes: [], tokens_in: 0, tokens_out: 0, error: false,
      cancelled: false, incomplete: false, precheck_blocked: false, precheck_hits: 0};
  }
  // 요청 한 건: 재생 시계보다 늦게 시작한 구간은 빼고, 아직 안 끝난 구간은 시계까지만 그리고 진행 중으로 둔다.
  // 실제 분석 API 가 진행 중 요청에 주는 모양을 따른다(app.js 는 d.in_progress 와 구간의 in_progress 로 판단)
  function replayTrace(d) {
    const now = RP.now;
    if (!d || !Array.isArray(d.spans) || !RP.rows.some(t => t.trace_id === d.trace_id && openAt(t, now))) return d;
    const done = new Set();
    const spans = d.spans.filter(s => s.start_us <= now).map(s => {
      if (s.start_us + s.duration_us <= now) { done.add(s.span_id); return s; }
      return {...s, duration_us: now - s.start_us, in_progress: true, attrs: {}, events: asList(s.events).filter(e => !e.ts_us || e.ts_us <= now),
        io: null, error: false, error_message: null, ttft_ms: null, tokens_in: null, tokens_out: null, tokens_per_sec: null, tokens_in_total: null, tokens_out_total: null};
    });
    return {...d, spans, in_progress: true, total_ms: (now - d.started_us) / 1000, answer: null, tokens: null,
      cancelled: false, incomplete: false, prechecks: [],
      skills_used: asList(d.skills_used).filter(k => d.spans.some(s => s.start_us <= now && s.attrs && s.attrs['app.skill.name'] === k)),
      causes: asList(d.causes).filter(c => done.has(c.span_id)).map(c => ({...c, provisional: true})),
      metrics: asList(d.metrics).filter(p => p.ts_us <= now)};
  }

  /* ---------- 알림 줄 ---------- */
  const notes = new Map();
  let nav = 0; // 화면이 바뀔 때마다 올린다. 요청을 보낼 때 값을 잡아 두고, 그 사이 화면이 바뀌었으면 알림을 띄우지 않는다
  function note(at, key, html) {
    if (at !== nav) return;
    notes.set(key, html);
    const el = document.getElementById('demoNote');
    if (!el) return;
    el.innerHTML = [...notes.values()].map(h => `<div>${h}</div>`).join('');
    el.hidden = false;
  }
  window.addEventListener('hashchange', () => { // app.js 의 라우터보다 먼저 등록돼 먼저 지운다
    nav++;
    notes.clear();
    const el = document.getElementById('demoNote');
    if (el) { el.hidden = true; el.innerHTML = ''; }
  });
  const picked = m => Object.entries(m.traces).filter(([, t]) => t.pick !== false); // 고르지 않은 요청은 상세만 담는다
  const traceLinks = m => picked(m).map(([id, t]) => `<a href="#/trace/${esc(id)}">${esc(t.label)}</a>`).join(' · ');

  /* ---------- 응답 ---------- */
  const json = (data, status = 200) => new Response(JSON.stringify(data), {status, headers: {'Content-Type': 'application/json'}});
  const notFound = () => json({detail: {status: 'not_found', message: '정적 데모 기록에 없음'}}, 404);

  function checkBaseline(q, at) {
    const nonDefault = BL_KEYS.some(k => q.has(k) && q.get(k) !== (DEFAULT_BL[k] ?? ''));
    if (nonDefault) note(at, 'bl', '정적 데모: 평소 기준은 기본값(최근 7일·같은 구간·300건)만 담았습니다. 바꾼 기준 대신 기본값 결과를 보여 줍니다.');
  }

  async function traceList(m, q) {
    await RP.ready;
    let rows = asList(await load('traces.json')).map(replayRow).filter(Boolean);
    const from = +q.get('from'), to = +q.get('to');
    // 화면은 지금 시각 기준 기간을 보낸다. 재생 시계를 지금으로 보고 같은 길이만큼 거슬러 간다
    if (from && to > from) rows = rows.filter(t => t.started_us >= (EMBED ? m.taken_at_us : RP.now) - (to - from));
    const svc = q.get('service'), minMs = +q.get('min_ms') || 0, needle = (q.get('q') || '').toLowerCase();
    rows = rows.filter(t => (!svc || t.service === svc || asList(t.services).includes(svc))
      && t.total_ms >= minMs && (q.get('error') !== 'true' || t.error)
      && (!needle || t.trace_id.startsWith(needle) || [t.query_preview, t.root_name].some(v => String(v || '').toLowerCase().includes(needle))));
    const detailed = rows.filter(t => m.traces[t.trace_id]);
    if (q.get('sort') === 'tokens') rows = [...rows].sort((a, b) => (b.tokens_in + b.tokens_out) - (a.tokens_in + a.tokens_out));
    else rows = [...rows].sort((a, b) => b.started_us - a.started_us);
    // 실제 API 처럼 앞 list_cap 건만 주되, 상세가 담긴 요청은 조건에 맞으면 항상 넣는다
    const head = rows.slice(0, m.list_cap);
    const ids = new Set(head.map(t => t.trace_id));
    const out = head.concat(detailed.filter(t => !ids.has(t.trace_id)));
    return q.get('sort') === 'tokens' ? out : out.sort((a, b) => b.started_us - a.started_us);
  }

  async function traceLogs(m, id, q, at) {
    const t = m.traces[id];
    const pack = t && t.logs ? await load(t.logs) : null;
    if (!pack) {
      if (t) note(at, 'logs', '정적 데모: 이 요청의 로그 줄은 용량 때문에 담지 않았습니다.');
      return {enabled: true, request_ids: [], lines: [], truncated: false, searched_files: []};
    }
    const want = (q.get('files') || '').split(',').filter(Boolean);
    const archive = q.get('archive') === '1';
    const def = new Set(pack.default_files || []);
    const src = !archive && want.length === def.size && want.every(f => def.has(f)) ? pack.default : pack.all;
    const keep = f => want.includes(f.split('/').pop()) && (archive || !f.startsWith('archive/'));
    return {...src, lines: asList(src.lines).filter(l => keep(l.file)), searched_files: asList(src.searched_files).filter(keep)};
  }

  async function compare(m, body, at) {
    const ids = [...new Set(asList(body && body.trace_ids))].sort();
    const hit = m.compare.find(c => c.ids.length === ids.length && [...c.ids].sort().every((x, i) => x === ids[i]));
    if (hit) return load(hit.file);
    note(at, 'cmp', `정적 데모: 회차 비교는 미리 계산한 묶음만 볼 수 있습니다 — ${m.compare.map(c => `<a href="#/compare?ids=${c.ids.map(encodeURIComponent).join(',')}">${esc(c.label)}</a>`).join(' · ')}`);
    return [];
  }

  const normUrl = u => String(u || '').trim().toLowerCase().replace(/\.git$/, '').replace(/\/+$/, '');
  const SKILL_ONLY = '정적 데모에서는 미리 점검한 스킬만 볼 수 있습니다. 사내 설치본에서는 아무 공개 링크나 zip 을 점검합니다.';
  async function skillsCheck(m, init) {
    let url = null;
    if (init && typeof init.body === 'string') { try { url = JSON.parse(init.body).url; } catch (e) { /* 본문 없음 */ } }
    const hit = url && m.skills.find(s => normUrl(s.url) === normUrl(url));
    if (hit) return json(await load(hit.file));
    return json({detail: SKILL_ONLY}, 400);
  }

  async function recommend(q) {
    const d = await load('skills-recommend.json');
    if (!d) return {collected_at: null, sources: [], categories: [], items: []};
    const cat = q.get('category'), needle = (q.get('q') || '').toLowerCase();
    const items = asList(d.items).filter(i => (!cat || asList(i.categories).includes(cat))
      && (!needle || ['name', 'summary_ko', 'publisher', 'notes'].some(f => String(i[f] || '').toLowerCase().includes(needle))));
    return {...d, items};
  }

  // 패키지 의존성 탭(/api/deps/*). 개요·상태·공지·패키지 상세는 떠 둔 파일, 그래프·검색은 static-deps.js 가 depmap 과 같은 계산으로 만든다
  async function deps(m, sub, q) {
    const D = window.demoDeps, projects = asList(m.deps), gone = detail => json({detail}, 404);
    const lockOf = pid => load(`deps/graph/${encodeURIComponent(pid)}.json`);
    if (sub === 'overview' || sub === 'status') return json(await load(`deps/${sub}.json`));
    if (sub === 'search') {
      const graphs = {};
      for (const pid of projects) graphs[pid] = await lockOf(pid);
      return json(D.search(graphs, q.get('q') || ''));
    }
    let x;
    if ((x = /^graph\/([^/]+)$/.exec(sub))) {
      const pid = decodeURIComponent(x[1]);
      if (!projects.includes(pid)) return gone('등록되지 않은 프로젝트다');
      const g = D.graph(await lockOf(pid), q.get('focus'), parseInt(q.get('depth'), 10) || 1);
      return g ? json(g) : gone('이 프로젝트에 없는 패키지다');
    }
    if ((x = /^package\/([^/]+)$/.exec(sub))) {
      const d = await load(`deps/package/${D.canon(decodeURIComponent(x[1]))}.json`);
      return d ? json(d) : gone('어느 프로젝트에도 없는 패키지다');
    }
    if ((x = /^findings\/([^/]+)$/.exec(sub))) {
      const pid = decodeURIComponent(x[1]);
      return projects.includes(pid) ? json(await load(`deps/findings/${encodeURIComponent(pid)}.json`)) : gone('등록되지 않은 프로젝트다');
    }
    return gone('Not Found');
  }

  async function answer(url, init, at) {
    const m = await manifest;
    if (!m) return json({detail: '정적 데모 기록(data/manifest.json)을 읽지 못했습니다'}, 503);
    const p = url.pathname, q = url.searchParams;
    if (p === '/healthz') return json({status: 'ok', jaeger: true, metrics_source: m.metrics_source});
    if (p.startsWith('/api/deps/')) return deps(m, p.slice('/api/deps/'.length), q);
    if (!p.startsWith('/api/skills')) checkBaseline(q, at);
    let x;
    if (p === '/api/traces') return json(await traceList(m, q));
    if ((x = /^\/api\/traces\/([0-9a-f]{32})$/.exec(p))) {
      const t = m.traces[x[1]];
      if (!t) {
        note(at, 'trace', `정적 데모: 이 요청은 상세 기록을 담지 않았습니다. 상세가 담긴 요청 — ${traceLinks(m)}`);
        return notFound();
      }
      await RP.ready;
      catchUp(x[1]);
      return json(replayTrace(await load(t.file)));
    }
    if ((x = /^\/api\/traces\/([0-9a-f]{32})\/causes$/.exec(p))) {
      const t = m.traces[x[1]];
      await RP.ready;
      if (t) catchUp(x[1]);
      return t ? json(asList(replayTrace(await load(t.file)).causes)) : notFound();
    }
    if ((x = /^\/api\/traces\/([0-9a-f]{32})\/logs$/.exec(p))) return json(await traceLogs(m, x[1], q, at));
    if ((x = /^\/api\/threads\/(.+)$/.exec(p))) {
      const id = decodeURIComponent(x[1]), f = m.threads[id];
      return json(f ? await load(f) : {chatroom_id: id, requests: []});
    }
    if (p === '/api/stats/spans/distribution') {
      const t = m.traces[q.get('trace_id')];
      const d = t && t.dist ? await load(t.dist) : null;
      const hit = d && d[`${q.get('name') || ''}\t${q.get('service') || ''}`];
      return hit ? json(hit) : notFound(); // 404 면 화면이 분포 칸을 숨긴다
    }
    if (p === '/api/compare') return json(await compare(m, init && typeof init.body === 'string' ? JSON.parse(init.body) : null, at));
    if (p === '/api/skills/check') return skillsCheck(m, init);
    if (p === '/api/skills/recommend') return json(await recommend(q));
    if (p === '/api/service-map' && q.get('route')) { // 지도에서 주소를 고르면 주소(와 노드)로 거른 지도
      const f = (m.maps || {})[`${q.get('route')}\t${q.get('node') || ''}`];
      if (f) return json(await load(f));
      note(at, 'map', '정적 데모: 이 주소로 거른 지도는 담지 않았습니다. 전체 지도를 보여 줍니다.');
    }
    const fixed = m.files[p];
    if (fixed) return json(await load(fixed));
    return notFound();
  }

  // 실제 서버처럼 잠깐 기다렸다 답해 불러오는 중 화면(뼈대)이 보이게 한다.
  // 경로를 처음 부를 때(화면을 처음 열 때) 400-900ms, 같은 경로를 다시 부를 때(5초 새로고침·재생)와 embed 모드는 150-300ms
  const called = new Set();
  const wait = path => {
    const first = !EMBED && !called.has(path);
    called.add(path);
    const ms = first ? 400 + Math.random() * 500 : 150 + Math.random() * 150;
    return new Promise(r => setTimeout(r, ms));
  };
  window.fetch = async (input, init) => {
    const url = new URL(typeof input === 'string' ? input : input.url, location.href);
    if (url.origin !== location.origin || !(url.pathname === '/healthz' || url.pathname.startsWith('/api/'))) return realFetch(input, init);
    const at = nav;
    await wait(url.pathname);
    return answer(url, init, at); // 기다린 뒤에 만들어 재생 시계가 답하는 순간과 맞게 한다
  };

  /* ---------- 화면 덧붙임: 상세가 담긴 요청 목록, 미리 점검한 스킬 고르기 ---------- */
  function skillPicker(m) {
    const form = document.getElementById('skUrlForm');
    if (!form || document.getElementById('demoSkPick')) return;
    const box = document.createElement('div');
    box.id = 'demoSkPick';
    box.className = 'demo-skpick';
    box.innerHTML = `<span class="mute">미리 점검한 스킬</span>${m.skills.map((s, i) => `<button type="button" class="btn" data-demo-skill="${i}">${esc(s.label)}</button>`).join('')}`;
    box.addEventListener('click', e => {
      const b = e.target.closest('[data-demo-skill]');
      if (!b) return;
      document.getElementById('skUrl').value = m.skills[+b.dataset.demoSkill].url;
      form.requestSubmit();
    });
    form.after(box);
  }
  document.addEventListener('DOMContentLoaded', async () => {
    const m = await manifest;
    const env = document.getElementById('env');
    if (env) env.innerHTML = '정적 데모<br>기록을 뜬 스냅숏';
    if (!m) return;
    const list = document.getElementById('demoPickList');
    if (list) {
      list.innerHTML = picked(m).map(([id, t]) => `<li><a href="#/trace/${esc(id)}">${esc(t.label)}</a>${t.preview ? ` <span>${esc(t.preview)}</span>` : ''}</li>`).join('');
      list.addEventListener('click', e => { if (e.target.closest('a')) document.getElementById('demoPicks').open = false; });
    }
    const view = document.getElementById('view');
    if (view) new MutationObserver(() => skillPicker(m)).observe(view, {childList: true});
    skillPicker(m);
  });
})();
