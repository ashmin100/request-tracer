/* 정적 데모 단계별 안내(튜토리얼). app.js 는 그대로 두고 화면 위에 덧씌운다.
   페이지를 열 때마다 자동으로 시작하고, 닫은 뒤에는 오른쪽 아래 버튼으로 다시 본다.
   단계마다 해시 경로로 옮겨 가리킬 요소가 그려질 때까지 기다린 뒤, 그 둘레만 밝게 두고 안내 카드를 띄운다.
   안내 중에는 기록 재생(static-api.js)을 멈추고 전체 기록을 보여 줘 가리킬 요소가 늘 있게 하고, 끝나면 재생을 처음부터 시작한다.
   scripts/build_site_demo.py 가 index.html 에 끼워 넣는다. 이 파일은 빌드가 덮어쓰지 않는다. */
'use strict';
(() => {
  if (new URLSearchParams(location.search).get('embed') === '1') return; // iframe 에 화면 하나로 넣을 때(embed.js)는 안내 없음
  // 사용량 저장을 약 15초 기다린 요청(원인 스위치 usage_wait). 별도 보고서도 같은 요청을 시나리오로 쓰므로 바꾸지 않는다
  const TRACE = '475bca1c4a24463c081eaed3dc262cba';
  const TOOL_SPAN = 'c752527a39bbdf0f'; // 그 요청의 요약 도구 구간(execute_tool summary)
  const WAIT_MS = 8000; // 가리킬 요소를 기다리는 시간. 정적 API 가 처음 부르는 경로에 0.9초까지 늦게 답한다
  const PAD = 6; // 밝게 두는 칸의 여유
  const GAP = 14; // 카드와 대상 사이
  const EDGE = 16; // 카드와 화면 가장자리 사이
  const GLIDE_MS = 420; // 단계가 바뀔 때 밝은 칸과 카드가 옮겨 가는 시간
  const narrow = matchMedia('(max-width: 560px)'); // 좁은 화면은 카드를 아래쪽 시트로 둔다

  const $ = s => document.querySelector(s);
  const $$ = s => [...document.querySelectorAll(s)];
  const shown = el => !!el && el.getClientRects().length > 0;
  const click = s => { const el = $(s); if (el) el.click(); };
  const sleep = ms => new Promise(r => setTimeout(r, ms));

  // 요청 한 건 화면을 실행 트리로 되돌리고, 오른쪽 칸의 탭을 고른다. 이전 단계로 돌아와도 같은 화면이 되게 한다
  const treeView = tab => {
    const t = $('.vtabs button[data-vw=tree]');
    if (t && t.getAttribute('aria-selected') !== 'true') t.click();
    if (tab) click(`.tabs button[data-p=${tab}]`);
  };

  /* ---------- 단계 ----------
     route: 옮길 해시 · ready: prep 전에 기다릴 선택자 · prep: 화면 상태 맞추기
     target: 가리킬 요소(하나 또는 배열, 없으면 화면 가운데 카드) · note: 본문 아래 작은 글 */
  const STEPS = [
    {
      title: 'Tracer 둘러보기',
      body: 'Tracer 는 AI 채팅 요청 한 건이 어느 단계에서 시간을 쓰고 어디서 실패했는지 추적해 보여 줍니다. 12월 2일 개발 서버에서 기록한 요청으로 주요 화면을 차례로 안내합니다.',
    },
    {
      route: '#/traces',
      ready: '#lfil',
      // 남아 있는 검색어·응답 시간대 거르기는 목록의 해제 칩으로 푼다(검색어를 풀면 시간대도 같이 풀린다)
      prep: () => ['q', 'bin'].forEach(k => click(`#lfil [data-clear=${k}]`)),
      // 다른 거르기로 목록이 비면 빈 목록 안내 칸을 가리킨다
      target: () => {
        const h = $('.lstwrap thead'), b = $('#lbody');
        return h ? [h, ...$$('.lstwrap tr.row').slice(0, 5)] : b && b.children.length && !b.querySelector('.loading') ? b : null;
      },
      title: '요청 목록',
      body: '사용자가 질문을 한 번 보낼 때 생기는 처리 한 건이 한 줄입니다. 시작 시각, 응답 시간, 토큰 수, 감지된 원인을 함께 보여 줘 먼저 살펴볼 요청을 고를 수 있습니다. 안내를 마치면 이 기록이 원래 순서대로 다시 재생됩니다.',
    },
    {
      route: `#/trace/${TRACE}`,
      ready: '#treeFold',
      prep: () => {
        treeView('causes');
        click('#treeFold button[data-f=open]');
        // 요약 도구 구간이 트리 칸 위쪽에 오게 내린다
        const rows = $('#rows'), r = $(`#rows .r[data-s="${TOOL_SPAN}"]`);
        if (rows && r) rows.scrollTop += r.getBoundingClientRect().top - rows.getBoundingClientRect().top - 60;
      },
      target: () => { const r = $('#rows'); return r && r.children.length ? [$('.thead'), r].filter(shown) : null; },
      title: '요청 한 건의 지연 구간',
      body: '첨부 파일 요약 요청의 실행 트리를 모두 펼쳤습니다. 막대 하나가 구간 하나의 시작과 길이입니다. 요약 도구 구간은 17.1초인데, 안쪽 모델 호출(1.9초)이 끝난 뒤 사용량 저장(es.write)이 시작되기까지 약 15초가 비어 있습니다.',
    },
    {
      route: `#/trace/${TRACE}`,
      ready: '.vtabs',
      prep: () => treeView('causes'),
      target: () => { const p = $('#p-causes'); return p && p.children.length ? [p.closest('.side').querySelector('.tabs'), p] : null; },
      title: '원인 카드',
      body: 'Tracer 가 규칙으로 찾아낸 지연 원인입니다. 이 요청에서는 도구 결과를 돌려주기 전 사용량 저장을 약 15초 기다린 것이 심각(빨간 띠)으로 잡혔습니다. 카드를 누르면 해당 구간으로 이동합니다.',
    },
    {
      route: '#/errors',
      target: () => ($('#egs .eg') ? [$('#efil'), $('#egs')] : null),
      title: '오류',
      body: '처리 중 난 오류를 같은 종류끼리 묶어 횟수와 발생 시점을 보여 줍니다. 도구가 실패를 예외로 던지지 않고 결과 글로 모델에 넘긴 경우도 「결과로 넘긴 오류」로 따로 모아, 겉으로는 정상인 요청의 숨은 실패를 찾을 수 있습니다.',
    },
    {
      route: '#/security',
      target: () => $('.sec > :first-child:not(.loading)'),
      title: '데이터 보안',
      body: '요청마다 회사 밖으로 나간 호출과 이메일·전화번호 같은 민감한 값을 세어 위험 등급을 매깁니다. 이 기록에서는 외부 호출이 없었고, 기록을 저장하기 전에 가린 민감한 값 12건이 잡혔습니다.',
    },
    {
      route: '#/skills',
      target: () => ($('#demoSkPick') ? [$('.skc .vlh'), $('#skUrlForm'), $('#demoSkPick')].filter(shown) : null),
      title: '스킬 점검',
      body: '외부에서 받은 에이전트 스킬을 설치하기 전에, 실행하지 않고 파일만 읽어 위험한 동작을 찾습니다. 미리 점검해 둔 스킬 버튼을 누르면 결과를 볼 수 있습니다.',
      note: '이 안내는 오른쪽 아래 「튜토리얼 다시 보기」로 다시 열 수 있습니다.',
    },
  ];

  /* ---------- 화면 조각 ---------- */
  let idx = -1, token = 0, raf = 0, cur = null, glide = 0, back = null; // back: 안내를 열기 전 포커스
  const ui = document.createElement('div');
  ui.className = 'tour';
  ui.hidden = true;
  ui.innerHTML = `<div class="tour-block"></div><div class="tour-block"></div><div class="tour-block"></div><div class="tour-block"></div>
    <div class="tour-hole"></div>
    <div class="tour-card" role="dialog" aria-modal="true" aria-labelledby="tourTitle" aria-describedby="tourBody">
      <div class="tour-prog" aria-hidden="true">${STEPS.map(() => '<i></i>').join('')}</div>
      <div class="tour-head"><span class="tour-count"></span><button type="button" class="tour-x" aria-label="안내 닫기">×</button></div>
      <div class="tour-in"><h2 id="tourTitle"></h2><p id="tourBody"></p><p class="tour-note"></p></div>
      <div class="tour-foot">
        <span class="tour-keys" aria-hidden="true"><kbd>←</kbd><kbd>→</kbd> 이동 <kbd>Esc</kbd> 닫기</span>
        <button type="button" class="tour-btn tour-prev"></button><button type="button" class="tour-btn pri tour-next"></button>
      </div>
    </div>`;
  const again = document.createElement('button');
  again.type = 'button';
  again.className = 'tour-again';
  again.textContent = '튜토리얼 다시 보기';
  const blocks = ui.querySelectorAll('.tour-block');
  const hole = ui.querySelector('.tour-hole'), card = ui.querySelector('.tour-card');
  const q = s => ui.querySelector(s);

  // 위에 붙어 있는 줄(안내 줄, 좁은 화면에서는 가로 메뉴도) 아래부터를 화면으로 본다. 넓은 화면의 세로 메뉴는 아래까지 길어 빠진다
  const topEdge = () => Math.max(0, ...['.demo-banner', '.nav'].map(s => $(s)).filter(shown)
    .map(e => e.getBoundingClientRect()).filter(r => r.top < 120 && r.bottom < innerHeight / 2).map(r => r.bottom));
  // 요소의 보이는 부분: 넘침을 자르는 조상(가로 스크롤 표, 트리 칸 등)과 화면 안으로 자른다
  function visibleRect(el) {
    const r = el.getBoundingClientRect();
    let [l, t, rr, b] = [r.left, r.top, r.right, r.bottom];
    for (let p = el.parentElement; p && p !== document.body; p = p.parentElement) {
      const cs = getComputedStyle(p);
      if (cs.overflowX === 'visible' && cs.overflowY === 'visible') continue;
      const pr = p.getBoundingClientRect();
      l = Math.max(l, pr.left); t = Math.max(t, pr.top); rr = Math.min(rr, pr.right); b = Math.min(b, pr.bottom);
    }
    return {l, t, r: rr, b};
  }
  // 좁은 화면에서는 아래 시트가 덮는 곳 위까지를 화면 끝으로 본다
  const bottomEdge = () => (narrow.matches ? card.getBoundingClientRect().top - GAP : innerHeight);
  function holeRect(els) {
    const rs = els.filter(shown).map(visibleRect).filter(x => x.r > x.l && x.b > x.t);
    if (!rs.length) return null;
    const u = {l: Math.min(...rs.map(x => x.l)), t: Math.min(...rs.map(x => x.t)), r: Math.max(...rs.map(x => x.r)), b: Math.max(...rs.map(x => x.b))};
    const h = {l: Math.max(u.l - PAD, 0), t: Math.max(u.t - PAD, topEdge()), r: Math.min(u.r + PAD, innerWidth), b: Math.min(u.b + PAD, innerHeight)};
    return h.r - h.l > 4 && h.b - h.t > 4 ? h : null;
  }
  const box = (el, l, t, w, h) => Object.assign(el.style, {left: `${l}px`, top: `${t}px`, width: `${Math.max(w, 0)}px`, height: `${Math.max(h, 0)}px`});
  // 밝은 칸 둘레의 투명한 막: 칸 밖 클릭만 막고, 가리킨 요소는 스크롤·마우스 올리기를 그대로 쓸 수 있다
  function drawHole(h) {
    const W = innerWidth, H = innerHeight, [bT, bB, bL, bR] = blocks;
    ui.classList.toggle('tour-none', !h);
    if (!h) { box(bT, 0, 0, W, H); [bB, bL, bR].forEach(e => box(e, 0, 0, 0, 0)); box(hole, W / 2, H / 2, 0, 0); return; }
    box(bT, 0, 0, W, h.t); box(bB, 0, h.b, W, H - h.b);
    box(bL, 0, h.t, h.l, h.b - h.t); box(bR, h.r, h.t, W - h.r, h.b - h.t);
    box(hole, h.l, h.t, h.r - h.l, h.b - h.t);
  }
  // 카드: 아래 → 위 → 오른쪽 → 왼쪽 순으로 화면 안에 들어가는 첫 자리. 없으면 오른쪽 아래 구석. 좁은 화면은 CSS 가 아래 시트로 둔다
  function placeCard(h) {
    if (narrow.matches) { card.style.left = card.style.top = ''; return; }
    const w = card.offsetWidth, ph = card.offsetHeight, W = innerWidth, H = innerHeight, top = topEdge() + EDGE;
    const clampX = x => Math.min(Math.max(x, EDGE), W - w - EDGE), clampY = y => Math.min(Math.max(y, top), H - ph - EDGE);
    let p = null;
    if (h) {
      const tries = [[clampX(h.l), h.b + GAP], [clampX(h.l), h.t - GAP - ph], [h.r + GAP, clampY(h.t)], [h.l - GAP - w, clampY(h.t)]];
      p = tries.find(([x, y]) => x >= EDGE && y >= top && x + w <= W - EDGE && y + ph <= H - EDGE);
    }
    if (!p) p = h ? [W - w - EDGE * 2, H - ph - EDGE * 2] : [(W - w) / 2, (H - ph) / 2];
    card.style.left = `${Math.round(p[0])}px`;
    card.style.top = `${Math.round(p[1])}px`;
  }
  function frame() {
    if (idx < 0) return;
    if (cur && cur.find) {
      const els = resolve(cur.find());
      if (els) cur.els = els; // 화면이 다시 그려져도 바뀐 요소를 따라간다
      else if (!(cur.els || []).some(e => e.isConnected)) cur.els = resolve($('.crumb')); // 다시 그린 화면에 대상이 없으면 제목 줄
    }
    const h = cur && cur.els ? holeRect(cur.els) : null;
    drawHole(h);
    placeCard(h);
    raf = requestAnimationFrame(frame);
  }
  // 보이는 요소만. 불러오는 중 자리(.loading)는 대상이 아니다
  const resolve = v => { const xs = (Array.isArray(v) ? v : [v]).filter(e => shown(e) && !e.classList.contains('loading')); return xs.length ? xs : null; };

  async function waitFor(fn, my) {
    for (const end = Date.now() + WAIT_MS; Date.now() < end; await sleep(100)) {
      if (my !== token) return null;
      const els = resolve(fn());
      if (els) return els;
    }
    return null;
  }
  function bringIntoView(els) {
    const r = els.map(e => e.getBoundingClientRect());
    const t = Math.min(...r.map(x => x.top)), b = Math.max(...r.map(x => x.bottom));
    const lo = topEdge() + EDGE, hi = bottomEdge() - EDGE;
    if (t >= lo && b <= hi) return;
    window.scrollBy(0, b - t <= hi - lo ? (t + b) / 2 - (lo + hi) / 2 : t - lo);
  }
  // 단계가 바뀔 때만 밝은 칸과 카드가 미끄러져 옮겨 간다. 그 밖에는 스크롤을 바로 따라간다
  function glideOnce() {
    ui.classList.add('tour-glide');
    clearTimeout(glide);
    glide = setTimeout(() => ui.classList.remove('tour-glide'), GLIDE_MS);
  }

  function fill(i) {
    const s = STEPS[i], last = i === STEPS.length - 1;
    q('#tourTitle').textContent = s.title;
    q('#tourBody').textContent = s.body;
    q('.tour-note').textContent = s.note || '';
    q('.tour-note').hidden = !s.note;
    q('.tour-count').textContent = `${i + 1} / ${STEPS.length}`;
    ui.querySelectorAll('.tour-prog i').forEach((b, k) => b.classList.toggle('on', k <= i));
    q('.tour-prev').textContent = i === 0 ? '건너뛰기' : '이전';
    q('.tour-next').textContent = i === 0 ? '시작하기' : last ? '마치기' : '다음';
    const inner = q('.tour-in');
    inner.classList.remove('tour-enter');
    void inner.offsetWidth; // 글이 바뀔 때마다 들어오는 움직임을 다시 튼다
    inner.classList.add('tour-enter');
  }

  async function go(i) {
    if (i >= STEPS.length) { end(); return; }
    i = Math.max(i, 0);
    const my = ++token, s = STEPS[i];
    idx = i;
    cur = null;
    card.classList.add('tour-wait');
    if (s.route && location.hash.split('?')[0] !== s.route) location.hash = s.route;
    if (s.ready) await waitFor(() => $(s.ready), my);
    if (my !== token) return;
    if (s.prep) { s.prep(); await sleep(150); }
    let els = s.target ? await waitFor(s.target, my) : null, find = s.target || null;
    if (my !== token) return;
    if (!els && s.target) { find = () => $('.crumb'); els = resolve(find()); } // 못 찾으면 화면 제목 줄
    fill(i);
    card.classList.remove('tour-wait');
    cur = {els, find};
    if (els) bringIntoView(els);
    glideOnce();
    q('.tour-next').focus({preventScroll: true});
  }
  function start() {
    back = document.activeElement;
    if (window.demoReplay) window.demoReplay.hold();
    document.documentElement.classList.add('tour-open');
    ui.hidden = false;
    again.hidden = true;
    cancelAnimationFrame(raf);
    raf = requestAnimationFrame(frame);
    go(0);
  }
  function end() {
    token++;
    idx = -1;
    cur = null;
    cancelAnimationFrame(raf);
    ui.hidden = true;
    document.documentElement.classList.remove('tour-open');
    again.hidden = false;
    // 열기 전 포커스로 돌려준다. 없으면(처음 자동으로 열린 경우) 다시 보기 버튼
    (back && back !== document.body && back.isConnected ? back : again).focus({preventScroll: true});
    back = null;
    if (window.demoReplay) window.demoReplay.release();
  }

  q('.tour-next').addEventListener('click', () => go(idx + 1));
  q('.tour-prev').addEventListener('click', () => (idx === 0 ? end() : go(idx - 1)));
  q('.tour-x').addEventListener('click', end);
  again.addEventListener('click', start);
  window.addEventListener('keydown', e => {
    if (idx < 0 || e.altKey || e.ctrlKey || e.metaKey) return;
    if (e.key === 'Tab') { // 안내 중에는 포커스가 카드 버튼 안에서만 돈다
      const fs = [...card.querySelectorAll('button')], i = fs.indexOf(document.activeElement), n = fs.length;
      fs[i < 0 ? (e.shiftKey ? n - 1 : 0) : (i + (e.shiftKey ? n - 1 : 1)) % n].focus();
      e.preventDefault();
      return;
    }
    // 밝은 칸 안의 입력 칸·실행 트리에서 누른 화살표·Esc 는 화면 몫이다
    if (e.target.closest && e.target.closest('input,textarea,select,[contenteditable],#rows')) return;
    if (e.key === 'ArrowRight') go(idx + 1);
    else if (e.key === 'ArrowLeft') { if (idx > 0) go(idx - 1); }
    else if (e.key === 'Escape') end();
    else return;
    e.preventDefault();
    e.stopPropagation();
  }, true);

  document.body.append(ui, again);
  start(); // 열 때마다 시작한다
})();
