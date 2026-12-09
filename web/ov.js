/* 현황. app.js 다음에 읽혀 ROUTES.overview 를 덮어쓴다.
   평소 값은 무채색, 색은 이상(빨강)·살펴볼 것(노랑)에만 쓴다. 위에서부터 지금 상태 → 숫자 → 시간축 → 서비스·원인 → 구간 순서.
   app.js 의 공용 함수(api, esc, crumb, view, gen, route, parseHash, loadingHtml, errorHtml, emptyHtml, showActual, onResize,
   fmtMs, fmtInt, fmtPct, fmtTime, asList, svcLabel, RULES)를 쓴다. */
'use strict';
(() => {
  const OV_RANGES = [['1h', '1시간', 3600], ['24h', '24시간', 86400], ['7d', '7일', 7 * 86400]];
  const OS = {range: '24h', sort: 'p90_ms', desc: true};
  const SLOW = 1.5;  // 이전 기간보다 p90 이 이 배수 이상이면 살펴볼 것
  const LV = ['ok', 'warn', 'bad'];
  const LV_TEXT = ['평소와 같음', '살펴볼 것 있음', '이상 있음'];
  const KIND = {service: '서비스', llm: '모델', es: '검색', file: '파일'};  // /api/overview 의 services[].kind
  const LIST_MAX = 500;  // 시간축에 그리는 요청 수 상한(/api/traces 의 limit 최댓값)
  let spans = [];

  ROUTES.overview = async (r, token) => {
    crumb(['현황']);
    OS.range = OV_RANGES.some(([k]) => k === r.q.get('range')) ? r.q.get('range') : '24h';
    view.innerHTML = `<div class="pad">${loadingHtml()}</div>`;
    const span = OV_RANGES.find(([k]) => k === OS.range)[2], now = Date.now() * 1000;
    const from = Math.round(now - span * 1e6), to = Math.round(now), q = `from=${from}&to=${to}`;
    const [ov, st, llm, list] = await Promise.allSettled([api(`/api/overview?${q}`), api(`/api/stats/spans?${q}`), api(`/api/metrics/llm?${q}`), api(`/api/traces?${q}&limit=${LIST_MAX}`)]);
    if (token !== gen) return;
    const failed = [ov, st, llm, list].filter(x => x.status === 'rejected');
    if (failed.length === 4) { view.innerHTML = `<div class="pad">${errorHtml(failed[0].reason)}</div>`; return; }
    const ovOk = ov.status === 'fulfilled' && ov.value && !Array.isArray(ov.value);
    const o = ovOk ? ov.value : {};
    const listOk = list.status === 'fulfilled';
    showActual(o.baseline);
    const traces = listOk ? asList(list.value, 'traces', 'items') : [];
    spans = st.status === 'fulfilled' ? asList(st.value, 'spans', 'items') : [];
    const pts = llm.status === 'fulfilled' ? asList(llm.value, 'points', 'items') : [];
    if (!o.requests && !traces.length) {
      // 요약을 못 받았으면 요청이 없는지 알 수 없다: 빈 화면 대신 실패를 알린다
      const html = ovOk ? await emptyHtml() : errorHtml(ov.reason);
      if (token !== gen) return;
      view.innerHTML = `<div class="pad">${ranges()}${html}</div>`;
      bindRanges();
      return;
    }

    const lab = OV_RANGES.find(([k]) => k === OS.range)[1];
    // 요약을 못 받았으면 숫자 칸은 요청 목록(끝난 요청)에서 계산한다
    const done = traces.filter(t => !t.in_progress), listErr = done.filter(t => t.error && !t.cancelled).length;
    const ms = done.map(t => t.total_ms);
    const k = ovOk ? o : {requests: done.length, p50_ms: quantile(ms, 0.5), p90_ms: quantile(ms, 0.9),
      error_requests: listErr, error_ratio: done.length ? listErr / done.length : null};
    const src = ovOk ? '' : ' (목록 기준)';
    const p90r = o.p90_prev_ms && o.p90_ms != null ? o.p90_ms / o.p90_prev_ms : null;
    const rules = Object.entries(o.rule_counts || {}).sort((a, b) => b[1] - a[1]);
    const waitMax = pts.length ? Math.max(...pts.map(p => p.waiting || 0)) : 0;
    // 살펴볼 것: 이상(2) 먼저, 그다음 살펴볼 것(1)
    const items = [];
    if (!ovOk && listErr) items.push([2, `오류 난 요청 ${fmtInt(listErr)}건`, `요약 대신 요청 목록의 끝난 요청 ${fmtInt(done.length)}건에서 셈`, '#/errors', '오류 보기']);
    if (o.error_requests) items.push([2, `오류 난 요청 ${fmtInt(o.error_requests)}건`, `${fmtInt(o.requests)}건 중 ${fmtPct(o.error_ratio)}, 오류 묶음 ${fmtInt(o.error_groups)}종`, '#/errors', '오류 보기']);
    if (p90r != null && p90r >= SLOW) items.push([1, `응답 p90 이 이전 ${lab}보다 ${p90r.toFixed(1)}배`, `${fmtMs(o.p90_prev_ms)} → ${fmtMs(o.p90_ms)}`, '#/traces', '요청 목록']);
    if (waitMax > 0) items.push([1, `모델 서버에 줄 선 요청 최대 ${fmtInt(waitMax)}건`, '아래 시간축의 노란 선', null, null]);
    if (rules.length) items.push([1, `가장 많은 느린 원인: ${RULES[rules[0][0]] || rules[0][0]}`, `${fmtInt(o.requests)}건 중 ${fmtInt(rules[0][1])}건`, null, null]);
    // 요약을 못 받았으면 오류가 없어도 「평소와 같음」이라고 하지 않는다
    const lv = items.reduce((m, x) => Math.max(m, x[0]), ovOk ? 0 : -1);
    const lvCls = lv < 0 ? 'na' : LV[lv], lvText = lv < 0 ? '확인 못 함' : LV_TEXT[lv];

    view.innerHTML = `<div class="pad ov">
      ${failed.length ? `<div class="note">일부 집계를 불러오지 못했습니다: ${esc(failed.map(f => f.reason && f.reason.message).join(', '))}</div>` : ''}
      ${ranges()}
      <section class="ov-state ${lvCls}" aria-label="지금 상태">
        <div class="ov-lamp"><i></i><b>${lvText}</b><span>${ovOk ? `최근 ${esc(lab)}, 요청 ${esc(fmtInt(o.requests))}건 기준` : `최근 ${esc(lab)} 요약을 불러오지 못했습니다`}</span></div>
        <ol class="ov-items">${items.length ? items.map(([l, t, d, href, go]) => `<li class="${LV[l]}"><i></i><b>${esc(t)}</b><span>${esc(d)}</span>${href ? `<a href="${href}">${esc(go)}</a>` : ''}</li>`).join('')
          : ovOk ? '<li class="ok"><i></i><b>살펴볼 것이 없습니다</b><span>오류·느려짐·대기 모두 기준 안</span></li>'
          : '<li class="na"><i></i><b>요약을 불러오지 못해 판단하지 않았습니다</b><span>오류·느려짐 기준은 요약 값으로 정합니다</span></li>'}</ol>
      </section>
      <div class="ov-kpis">
        ${kpi('요청', fmtInt(k.requests), ovOk ? traffic(traces) : `요청 목록 기준${traces.length >= LIST_MAX ? `, 최근 ${fmtInt(LIST_MAX)}건` : ''}`, 0)}
        ${kpi('응답 p50', fmtMs(k.p50_ms), '절반이 이보다 빠름' + src, 0)}
        ${kpi('응답 p90', fmtMs(k.p90_ms), ovOk ? delta(o.p90_prev_ms, o.p90_ms, p90r, lab) : '요청 목록 기준', p90r != null && p90r >= SLOW ? 1 : 0)}
        ${kpi('오류 난 요청', fmtPct(k.error_ratio), `${fmtInt(k.error_requests)}건${src}`, k.error_requests ? 2 : 0)}
        ${kpi('원인 걸린 요청', fmtPct(o.cause_ratio), '느린 원인 규칙에 하나라도 걸림', 0)}
      </div>
      <section class="ov-panel ov-time" aria-label="시간축">
        <div class="ov-ph"><b>시간에 따라</b><span class="mute">점 하나가 요청 하나(높이 = 걸린 시간, 로그 축). 아래는 같은 시간축의 모델 서버.${traces.length >= LIST_MAX ? ` 요청이 많아 최근 ${fmtInt(LIST_MAX)}건만 그림.` : ''}</span></div>
        <div id="ovTime" class="ov-fig"></div>
      </section>
      <div class="ov-two">
        <section class="ov-panel" aria-label="서비스별">
          <div class="ov-ph"><b>서비스별 신호</b><a href="#/map" class="mute">서비스 지도에서 보기</a></div>
          <div class="ov-x">${ovOk ? svcTable(asList(o.services)) : '<p class="mute">요약을 불러오지 못했습니다.</p>'}</div>
        </section>
        <section class="ov-panel" aria-label="느린 원인">
          <div class="ov-ph"><b>느린 원인</b><span class="mute">원인 규칙별 걸린 요청 수</span></div>
          ${rules.length ? `<div class="ov-rules">${rules.slice(0, 8).map(([k, n]) => `<div><span>${esc(RULES[k] || k)}</span><i style="--w:${(n / rules[0][1] * 100).toFixed(1)}%"></i><b>${esc(fmtInt(n))}</b></div>`).join('')}</div>` : ovOk ? '<p class="mute">걸린 원인이 없습니다.</p>' : '<p class="mute">요약을 불러오지 못했습니다.</p>'}${rules.length > 8 ? `<p class="mute ov-more">그 밖에 ${rules.length - 8}개 규칙</p>` : ''}
        </section>
      </div>
      <section class="ov-panel" aria-label="구간별">
        <div class="ov-ph"><b>구간별</b><span class="mute">최근 ${esc(lab)}, ${esc(fmtInt(spans.length))}개 구간, 제목을 누르면 정렬이 바뀝니다</span></div>
        <div class="ov-scroll" id="ovSpans"></div>
      </section>
    </div>`;
    $('ovSpans').innerHTML = spanTable();
    $('ovSpans').onclick = e => {
      const b = e.target.closest('button[data-sort]');
      if (!b) return;
      OS.desc = OS.sort === b.dataset.sort ? !OS.desc : b.dataset.sort !== 'name';
      OS.sort = b.dataset.sort;
      $('ovSpans').innerHTML = spanTable();
    };
    bindRanges();
    const fig = $('ovTime');
    let mpts = pts;
    if (traces.length) {
      const t0 = Math.min(...traces.map(t => t.started_us)), t1 = Math.max(...traces.map(t => t.started_us + t.total_ms * 1e3));
      const pad = timePad(t0, t1);
      try { mpts = asList(await api(`/api/metrics/llm?from=${Math.round(t0 - pad)}&to=${Math.round(t1 + pad)}`), 'points', 'items'); } catch { /* 위에서 받은 값 그대로 */ }
      if (token !== gen) return;
    }
    const wmax = Math.max(0, ...mpts.map(p => p.waiting || 0));
    if (wmax > 0 && !waitMax) {  // 기록 구간으로 다시 받은 지표에서 대기가 보이면 살펴볼 것에 더한다
      const ol = view.querySelector('.ov-items');
      ol.querySelector('li.ok, li.na')?.remove();
      ol.insertAdjacentHTML('beforeend', `<li class="warn"><i></i><b>모델 서버에 줄 선 요청 최대 ${esc(fmtInt(wmax))}건</b><span>아래 시간축의 노란 선</span></li>`);
      const st = view.querySelector('.ov-state');
      // 처음 받은 지표에서 찾았을 때와 같게: 평소(ok)·확인 못 함(na)이면 살펴볼 것으로 올린다
      for (const c of ['ok', 'na']) if (st.classList.contains(c)) { st.classList.replace(c, 'warn'); st.querySelector('.ov-lamp b').textContent = LV_TEXT[1]; }
    }
    onResize(fig, () => drawTime(fig, traces, mpts, listOk));
  };

  const bindRanges = () => {
    view.querySelector('.ov-range').onclick = e => {
      const b = e.target.closest('button[data-r]');
      if (b && b.dataset.r !== OS.range) location.hash = `#/overview?range=${b.dataset.r}`;
    };
  };
  // 시간축 양옆 여백: 기록 길이의 3%, 짧아도 5분(요청이 1건이면 눈금이 모두 같은 시각이 되지 않게)
  const timePad = (t0, t1) => Math.max((t1 - t0) * 0.03, 3e8);
  const ranges = () => `<div class="ov-bar"><span class="seg ov-range" role="group" aria-label="기간">${OV_RANGES.map(([k, l]) => `<button type="button" data-r="${k}" aria-pressed="${k === OS.range}">${l}</button>`).join('')}</span></div>`;
  const kpi = (label, value, sub, lv) => `<div class="ov-kpi ${LV[lv]}"><span>${esc(label)}</span><b>${esc(value)}</b><small>${esc(sub)}</small></div>`;
  function delta(prev, cur, ratio, lab) {
    if (prev == null) return `이전 ${lab} 기록 없음`;
    if (cur == null || ratio == null) return `이전 ${lab} ${fmtMs(prev)}`;
    if (Math.abs(cur - prev) < 1) return `이전 ${lab}과 같음`;
    return `이전 ${lab} ${fmtMs(prev)}, ${ratio >= 1 ? '+' : ''}${Math.round((ratio - 1) * 100)}%`;
  }
  function traffic(traces) {
    if (traces.length < 2) return '';
    const t = traces.map(x => x.started_us).sort((a, b) => a - b), min = (t[t.length - 1] - t[0]) / 6e7;
    return min > 0 ? `분당 ${(traces.length / min).toFixed(1)}건 (기록 구간 기준)` : '';
  }

  function svcTable(svcs) {
    if (!svcs.length) return '<p class="mute">서비스 기록이 없습니다.</p>';
    const max = Math.max(...svcs.map(s => s.p90_ms || 0), 1);
    return `<table class="ov-t ov-svc"><thead><tr><th>서비스</th><th class="num">요청</th><th class="num">p50</th><th class="num ov-wide">p90</th><th class="num ov-err">오류율</th></tr></thead><tbody>
      ${svcs.map(s => `<tr class="${s.error_rate > 0 ? 'bad' : ''}"><td><i class="ov-dot"></i>${esc(svcLabel(s.name))}${s.kind === 'service' ? '' : ` <span class="mute">${esc(KIND[s.kind] || s.kind)}</span>`}</td>
        <td class="num">${esc(fmtInt(s.requests))}</td><td class="num">${esc(fmtMs(s.p50_ms))}</td>
        <td class="num ov-wide"><span class="ov-bar1"><i style="--w:${(s.p90_ms / max * 100).toFixed(1)}%"></i></span>${esc(fmtMs(s.p90_ms))}</td>
        <td class="num ov-err">${esc(fmtPct(s.error_rate))}</td></tr>`).join('')}</tbody></table>`;
  }

  function spanTable() {
    const k = OS.sort, dir = OS.desc ? -1 : 1;
    const rows = [...spans].sort((a, b) => (k === 'name' ? String(a.name).localeCompare(String(b.name)) : (a[k] ?? -1) - (b[k] ?? -1)) * dir);
    const max = Math.max(...spans.map(s => s.p90_ms || 0), 1);
    const th = (key, l, cls = '') => `<th class="${cls}" aria-sort="${OS.sort === key ? (OS.desc ? 'descending' : 'ascending') : 'none'}"><button type="button" data-sort="${key}">${l}${OS.sort === key ? (OS.desc ? ' ▾' : ' ▴') : ''}</button></th>`;
    return `<table class="ov-t ov-sp"><thead><tr>${th('name', '구간')}<th>서비스</th>${th('count', '건수', 'num')}${th('p50_ms', 'p50', 'num')}${th('p90_ms', 'p90', 'num ov-wide')}${th('error_ratio', '오류율', 'num ov-err')}</tr></thead><tbody>
      ${rows.map(s => `<tr class="${s.error_ratio > 0 ? 'bad' : ''}"><td class="ov-name" title="${esc(s.name)}">${esc(s.name)}</td><td class="mute">${esc(svcLabel(s.service || ''))}</td>
        <td class="num">${esc(fmtInt(s.count))}</td><td class="num">${esc(fmtMs(s.p50_ms))}</td>
        <td class="num ov-wide"><span class="ov-bar1"><i style="--w:${((s.p90_ms || 0) / max * 100).toFixed(1)}%"></i></span>${esc(fmtMs(s.p90_ms))}</td>
        <td class="num ov-err">${esc(fmtPct(s.error_ratio))}</td></tr>`).join('')}</tbody></table>`;
  }

  // 요청 점(위)과 모델 서버 처리 중·대기(아래)를 같은 시간축에 그린다. 시간축은 기록이 있는 구간.
  function drawTime(el, traces, pts, listOk) {
    const W = el.clientWidth, H = 240, L = 52, R = 12, T = 10, TOP = 130, GAP = 26, B = 22;
    if (!W || !traces.length) { el.innerHTML = `<p class="mute">${listOk ? '이 기간에 요청이 없습니다.' : '요청 목록을 불러오지 못했습니다.'}</p>`; return; }
    const t0 = Math.min(...traces.map(t => t.started_us)), t1 = Math.max(...traces.map(t => t.started_us + t.total_ms * 1e3));
    const pad = timePad(t0, t1), a = t0 - pad, b = t1 + pad;
    const x = us => L + (us - a) / (b - a) * (W - L - R);
    const ms = traces.map(t => Math.max(1, t.total_ms)), lo = Math.min(...ms) / 1.6, hi = Math.max(...ms) * 1.6;
    const y = v => T + TOP - (Math.log10(Math.max(v, lo)) - Math.log10(lo)) / (Math.log10(hi) - Math.log10(lo)) * TOP;
    let yt = [100, 1e3, 1e4, 6e4, 6e5].filter(v => v >= lo && v <= hi);  // 0.1초·1초·10초·1분·10분
    if (yt.length < 2) yt = [10, 20, 50, 100, 200, 500, 1e3, 2e3, 5e3, 1e4, 2e4, 3e4, 6e4, 12e4, 3e5, 6e5].filter(v => v >= lo && v <= hi);  // 범위가 좁으면 1·2·5 눈금
    const inPts = pts.filter(p => p.ts_us >= a && p.ts_us <= b);
    const mTop = T + TOP + GAP, mH = H - mTop - B;
    const mmax = Math.max(2, ...inPts.map(p => Math.max(p.running || 0, p.waiting || 0)));
    const my = v => mTop + mH - v / mmax * mH;
    const line = (k) => inPts.map((p, i) => `${i ? 'L' : 'M'}${x(p.ts_us).toFixed(1)},${my(p[k] || 0).toFixed(1)}`).join('');
    const ticks = 5, multi = b - a > 864e8;
    const xt = Array.from({length: ticks}, (_, i) => a + (b - a) * (i + .5) / ticks);
    const fmtT = us => { const s = fmtTime(us, multi); return multi ? s.slice(0, -3) : s.slice(-8, -3); };
    el.innerHTML = `<svg width="${W}" height="${H}" role="img" aria-label="요청 ${traces.length}건의 시간 분포와 모델 서버 상태">
      ${yt.map(v => `<line class="g" x1="${L}" x2="${W - R}" y1="${y(v)}" y2="${y(v)}"/><text class="yl" x="${L - 6}" y="${y(v) + 4}">${fmtMs(v)}</text>`).join('')}
      ${traces.map(t => `<circle class="pt${t.error ? ' bad' : ''}" cx="${x(t.started_us).toFixed(1)}" cy="${y(t.total_ms).toFixed(1)}" r="4.5"><title>${esc(fmtTime(t.started_us, true))}  ${esc(fmtMs(t.total_ms))}${t.error ? '  오류' : ''}\n${esc(t.query_preview || t.root_name || '')}</title></circle>`).join('')}
      <text class="lane" x="${L}" y="${mTop - 8}">모델 서버 ${inPts.length && inPts[0].source === 'trace_estimate' ? '(실행 기록으로 추정)' : ''}</text>
      <line class="g" x1="${L}" x2="${W - R}" y1="${my(0)}" y2="${my(0)}"/><text class="yl" x="${L - 6}" y="${my(mmax) + 4}">${mmax}</text><text class="yl" x="${L - 6}" y="${my(0) + 4}">0</text>
      ${inPts.length ? `<path class="run" d="${line('running')}"/><path class="wait" d="${line('waiting')}"/>` : `<text class="lane" x="${(L + W - R) / 2}" y="${mTop + mH / 2}" text-anchor="middle">이 구간에 모델 서버 지표가 없습니다</text>`}
      ${xt.map(t => `<text class="xl" x="${x(t)}" y="${H - 4}">${esc(fmtT(t))}</text>`).join('')}
    </svg>
    <div class="ov-leg"><span><i class="pt"></i>요청</span><span><i class="pt bad"></i>오류 난 요청</span><span><i class="ln run"></i>모델 서버 처리 중</span><span><i class="ln wait"></i>대기</span></div>`;
  }
  // app.js 가 읽히면서 이미 자리표시로 한 번 그렸으면 다시 그린다(옛 호출은 token 이 바뀌어 그만둔다)
  if (parseHash().name === 'overview') route();
})();
