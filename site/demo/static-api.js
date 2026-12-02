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

  /* ---------- 알림 줄 ---------- */
  const notes = new Map();
  function note(key, html) {
    notes.set(key, html);
    const el = document.getElementById('demoNote');
    if (!el) return;
    el.innerHTML = [...notes.values()].map(h => `<div>${h}</div>`).join('');
    el.hidden = false;
  }
  window.addEventListener('hashchange', () => { // app.js 의 라우터보다 먼저 등록돼 먼저 지운다
    notes.clear();
    const el = document.getElementById('demoNote');
    if (el) { el.hidden = true; el.innerHTML = ''; }
  });
  const traceLinks = m => Object.entries(m.traces).map(([id, t]) => `<a href="#/trace/${esc(id)}">${esc(t.label)}</a>`).join(' · ');

  /* ---------- 응답 ---------- */
  const json = (data, status = 200) => new Response(JSON.stringify(data), {status, headers: {'Content-Type': 'application/json'}});
  const notFound = () => json({detail: {status: 'not_found', message: '정적 데모 기록에 없음'}}, 404);
  const asList = v => (Array.isArray(v) ? v : []);

  function checkBaseline(q) {
    const nonDefault = BL_KEYS.some(k => q.has(k) && q.get(k) !== (DEFAULT_BL[k] ?? ''));
    if (nonDefault) note('bl', '정적 데모: 평소 기준은 기본값(최근 7일·같은 구간·300건)만 담았습니다. 바꾼 기준 대신 기본값 결과를 보여 줍니다.');
  }

  async function traceList(m, q) {
    let rows = asList(await load('traces.json'));
    const from = +q.get('from'), to = +q.get('to');
    // 화면은 지금 시각 기준 기간을 보낸다. 기록을 뜬 시각을 지금으로 보고 같은 길이만큼 거슬러 간다
    if (from && to > from) rows = rows.filter(t => t.started_us >= m.taken_at_us - (to - from));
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

  async function traceLogs(m, id, q) {
    const t = m.traces[id];
    const pack = t && t.logs ? await load(t.logs) : null;
    if (!pack) {
      if (t) note('logs', '정적 데모: 이 요청의 로그 줄은 용량 때문에 담지 않았습니다.');
      return {enabled: true, request_ids: [], lines: [], truncated: false, searched_files: []};
    }
    const want = (q.get('files') || '').split(',').filter(Boolean);
    const archive = q.get('archive') === '1';
    const def = new Set(pack.default_files || []);
    const src = !archive && want.length === def.size && want.every(f => def.has(f)) ? pack.default : pack.all;
    const keep = f => want.includes(f.split('/').pop()) && (archive || !f.startsWith('archive/'));
    return {...src, lines: asList(src.lines).filter(l => keep(l.file)), searched_files: asList(src.searched_files).filter(keep)};
  }

  async function compare(m, body) {
    const ids = [...new Set(asList(body && body.trace_ids))].sort();
    const hit = m.compare.find(c => c.ids.length === ids.length && [...c.ids].sort().every((x, i) => x === ids[i]));
    if (hit) return load(hit.file);
    note('cmp', `정적 데모: 회차 비교는 미리 계산한 묶음만 볼 수 있습니다 — ${m.compare.map(c => `<a href="#/compare?ids=${c.ids.map(encodeURIComponent).join(',')}">${esc(c.label)}</a>`).join(' · ')}`);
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

  async function answer(url, init) {
    const m = await manifest;
    if (!m) return json({detail: '정적 데모 기록(data/manifest.json)을 읽지 못했습니다'}, 503);
    const p = url.pathname, q = url.searchParams;
    if (p === '/healthz') return json({status: 'ok', jaeger: true, metrics_source: m.metrics_source});
    if (!p.startsWith('/api/skills')) checkBaseline(q);
    let x;
    if (p === '/api/traces') return json(await traceList(m, q));
    if ((x = /^\/api\/traces\/([0-9a-f]{32})$/.exec(p))) {
      const t = m.traces[x[1]];
      if (!t) {
        note('trace', `정적 데모: 이 요청은 상세 기록을 담지 않았습니다. 상세가 담긴 요청 — ${traceLinks(m)}`);
        return notFound();
      }
      return json(await load(t.file));
    }
    if ((x = /^\/api\/traces\/([0-9a-f]{32})\/causes$/.exec(p))) {
      const t = m.traces[x[1]];
      return t ? json(asList((await load(t.file)).causes)) : notFound();
    }
    if ((x = /^\/api\/traces\/([0-9a-f]{32})\/logs$/.exec(p))) return json(await traceLogs(m, x[1], q));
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
    if (p === '/api/compare') return json(await compare(m, init && typeof init.body === 'string' ? JSON.parse(init.body) : null));
    if (p === '/api/skills/check') return skillsCheck(m, init);
    if (p === '/api/skills/recommend') return json(await recommend(q));
    const fixed = m.files[p];
    if (fixed) return json(await load(fixed));
    return notFound();
  }

  window.fetch = (input, init) => {
    const url = new URL(typeof input === 'string' ? input : input.url, location.href);
    if (url.origin !== location.origin || !(url.pathname === '/healthz' || url.pathname.startsWith('/api/'))) return realFetch(input, init);
    return answer(url, init);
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
      list.innerHTML = Object.entries(m.traces).map(([id, t]) => `<li><a href="#/trace/${esc(id)}">${esc(t.label)}</a>${t.preview ? ` <span>${esc(t.preview)}</span>` : ''}</li>`).join('');
      list.addEventListener('click', e => { if (e.target.closest('a')) document.getElementById('demoPicks').open = false; });
    }
    const view = document.getElementById('view');
    if (view) new MutationObserver(() => skillPicker(m)).observe(view, {childList: true});
    skillPicker(m);
  });
})();
