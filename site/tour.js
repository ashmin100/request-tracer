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

  // 같은 질문 3건(재현 스위치 없음 / 저장 대기 / 모델 서버 대기열)을 찾는 검색어와 그 3건의 회차 비교 묶음(manifest.json 의 compare)
  const QUERY = '첨부 파일을 세 줄로';
  const CMP = ['e90684d7410c99df770d6e2093871b4b', TRACE, 'd26382f158c684eb88393d48cdf7a92e'];
  const SKILL_PICK = '1'; // 미리 점검한 스킬 중 결과가 있는 playwright-cli
  // 위쪽 검색창으로 목록 검색어를 넣는다(app.js 의 searchForm 이 LF.q 를 바꾸고 목록으로 옮긴다)
  const search = v => { const b = $('#searchBox'), f = $('#searchForm'); if (b && f) { b.value = v; f.requestSubmit(); } };
  // 트리 줄의 깊이(들여쓰기 칸 수)
  const depth = r => r.querySelectorAll('.nm > .g').length;
  // 스킬 점검 결과는 화면 안의 스크롤 칸에 그려진다. 예시를 골라 결과를 띄우고, 그려지면 sel 을 칸과 화면 안으로 한 번 옮긴다
  const showSkill = sel => {
    if (!/playwright-cli/.test(($('#skResult .sksum') || {}).textContent || '')) click(`#demoSkPick [data-demo-skill="${SKILL_PICK}"]`);
    const bring = n => { const f = $(sel); if (f && /playwright-cli/.test($('#skResult .sksum').textContent)) f.scrollIntoView({block: 'center', behavior: 'instant'}); else if (n) setTimeout(() => bring(n - 1), 100); };
    bring(30);
  };

  /* ---------- 단계 ----------
     route: 옮길 해시 · ready: prep 전에 기다릴 선택자 · prep: 화면 상태 맞추기
     target: 가리킬 요소(하나 또는 배열, 없으면 화면 가운데 카드) · note: 본문 아래 작은 글 */
  const STEPS = [
    {
      title: 'Tracer 둘러보기',
      body: 'Tracer 는 AI 채팅 요청 한 건이 어느 단계에서 시간을 쓰고 어디서 실패했는지 추적해 보여 줍니다. 실제로 도입하면 요청이 들어오는 대로 목록에 쌓이고, 아직 처리 중인 요청은 구간이 하나씩 채워지는 모습이 보입니다. 이 데모는 그 모습을 보여 주려고 12월 2일 개발 서버에서 약 35분 동안 기록한 요청 28건을 들어온 순서대로 다시 흘립니다. 기다리지 않도록 12배 빠르게 흘리고, 진행 중인 요청을 열면 실제 속도로 바꿉니다.',
      note: '안내 중에는 재생을 멈추고 기록 전체를 보여 줍니다. 안내를 마치면 처음부터 다시 재생합니다.',
    },
    {
      route: '#/traces',
      ready: '#lfil',
      prep: () => { click('#lfil [data-clear=bin]'); search(QUERY); },
      // 검색어가 걸린 뒤 다시 그려진 목록을 가리킨다
      target: () => {
        const rs = $$('.lstwrap tr.row');
        return $('#lfil [data-clear=q]') && rs.length && rs.length <= 5 ? [$('.lstwrap thead'), ...rs] : null;
      },
      title: '목록에서 같은 질문 찾기',
      body: '사용자가 질문을 한 번 보낼 때 생기는 처리 한 건이 한 줄입니다. 검색창에 질문 일부(「첨부 파일을 세 줄로」)를 넣으면 같은 질문을 보낸 요청 3건이 남습니다. 가장 오래 걸린 29.3초 요청에는 「모델 서버 대기열」, 22.4초 요청에는 「저장 대기」 원인이 붙어 있습니다. 22.4초 요청을 따라가 봅니다.',
    },
    {
      route: `#/trace/${TRACE}`,
      ready: '.tsum',
      prep: () => treeView('causes'),
      target: () => [$('.tsum'), $('.mini')].filter(Boolean),
      title: '요청 한 건 열기',
      body: '맨 위 줄은 이 요청의 전체 시간(22.4초), 고른 평소 기준으로 계산한 평소 시간(21.0초), 거친 서비스 수, 구간 수(141개), 토큰 수입니다. 아래 작은 그림은 구간 141개를 시간축에 한 번에 펼친 것입니다.',
    },
    {
      route: `#/trace/${TRACE}`,
      ready: '#treeFold',
      prep: () => {
        treeView('causes');
        // 앱의 기본 펼침(원인이 붙은 구간까지 가는 길)에서 요약 도구만 펼친다
        const t = $(`#rows .cr[data-tog="${TOOL_SPAN}"]`);
        if (t && t.textContent === '▸') t.click();
        const rows = $('#rows'), r = $(`#rows .r[data-s="${TOOL_SPAN}"]`);
        if (rows && r) rows.scrollTop += r.getBoundingClientRect().top - rows.getBoundingClientRect().top - 60;
      },
      // 요약 도구 줄과 그 아래 하위 줄(빈칸 줄 포함)
      target: () => {
        const all = [...($('#rows') || {children: []}).children], i = all.findIndex(r => r.dataset.s === TOOL_SPAN);
        if (i < 0) return null;
        const d = depth(all[i]), out = [all[i]];
        for (let k = i + 1; k < all.length && depth(all[k]) > d; k++) out.push(all[k]);
        return out.length > 1 ? out : null;
      },
      title: '요약 도구 구간 펼치기',
      body: '막대 하나가 구간 하나의 시작과 길이입니다. 요약 도구는 17.1초인데 안쪽 모델 호출은 1.9초 만에 끝납니다. 그 뒤 하위 구간이 기록되지 않은 15.0초가 빗금 줄로 표시되고, 도구가 끝나기 직전에 사용량 저장(es.write, 81ms)이 나옵니다.',
    },
    {
      route: `#/trace/${TRACE}`,
      ready: '.vtabs',
      prep: () => treeView('causes'),
      target: () => { const p = $('#p-causes'); return p && p.children.length ? [p.closest('.side').querySelector('.tabs'), p] : null; },
      title: '원인 카드',
      body: '원인 규칙에 걸린 구간에 이름과 근거 수치를 붙입니다. 「도구 결과 반환 전 저장 대기 15.08초」는 도구 안 마지막 모델 호출이 끝난 뒤 도구가 끝날 때까지 15.08초가 비었고, 그 사이 ES 쓰기는 0.08초였다는 뜻입니다. 저장이 느렸던 것이 아니라 저장 앞에서 멈춰 있던 시간입니다. 카드를 누르면 그 구간으로 이동합니다.',
    },
    {
      route: `#/trace/${TRACE}`,
      ready: '.vtabs',
      prep: () => { click(`#rows .r[data-s="${TOOL_SPAN}"]`); treeView('span'); },
      target: () => { const d = $('#spDist'); return d && d.querySelector('svg') ? d : null; },
      title: '평소 걸리는 시간과 비교',
      body: '요약 도구 구간을 고르면 「구간 상세」에 같은 이름 구간의 최근 7일 기록 분포가 나옵니다. 평소 가운데값(p50)은 4.9초, 느린 쪽 10%가 시작되는 값(p90)은 16.5초이고 이번은 17.1초입니다. 평소 기준으로 삼을 기간과 묶음은 위쪽에서 바꿀 수 있습니다.',
    },
    {
      route: `#/compare?ids=${CMP.join(',')}`,
      target: () => { const t = $('#view .scroll'); return t ? [t, t.nextElementSibling].filter(Boolean) : null; },
      title: '같은 질문의 다른 회차와 비교',
      body: '같은 질문 3건의 구간별 시간을 한 표에 놓았습니다. 2회(이 요청)는 모델 구간이 셋 중 가장 짧은데(도구 안 LLM 1.9초, 메인 LLM 3.3초) 전체는 22.4초라, 시간이 모델 밖에서 쓰였습니다. 1회는 ES 저장이 6.1초, 3회는 모델 서버 대기열로 메인 LLM 이 16.6초입니다. 같은 증상이어도 회차마다 원인이 다릅니다.',
    },
    {
      title: '여기까지의 결론',
      body: '이 요청이 늦게 끝난 이유는 모델이 아니라, 요약 도구가 결과를 돌려주기 전 사용량 저장 앞에서 약 15초 멈춰 있었던 것입니다. 살펴볼 곳은 모델 서버나 ES 쓰기 속도가 아니라 도구가 저장을 기다리는 부분입니다. 목록, 실행 트리, 원인 카드, 평소 분포, 회차 비교로 여기까지 좁혀집니다.',
      note: '다음부터는 같은 기록을 오류·데이터 보안·서비스 단위로 묶어 보는 화면과, 기록과 별개로 쓰는 스킬 점검입니다.',
    },
    {
      route: '#/errors',
      target: () => ($('#egs .eg') ? [$('#efil'), $('#egs'), $('#edet')].filter(shown) : null),
      title: '오류',
      body: '처리 중 난 오류를 같은 종류끼리 묶어 횟수와 발생 시점을 보여 주고, 묶음을 고르면 어느 구간의 오류가 요청 실패로 번졌는지 경로로 보여 줍니다. 도구가 실패를 예외로 던지지 않고 결과 글로 모델에 넘긴 경우는 「결과로 넘김」으로 따로 표시해, 겉으로는 정상인 요청의 숨은 실패를 찾습니다.',
    },
    {
      route: '#/security',
      target: () => $('.sec > :first-child:not(.loading)'),
      title: '데이터 보안',
      body: '요청마다 회사 밖으로 나간 호출과 이메일·전화번호 같은 민감한 값을 세어 위험 등급을 매깁니다. 이 기록에서는 외부 호출이 없었고, 기록을 저장하기 전에 가린 민감한 값 12건이 잡혔습니다. 사람 단위 기록은 만들지 않고 요청 단위로만 셉니다.',
    },
    {
      route: '#/map',
      target: () => { const b = $('#mpBody'); return b && b.querySelector('#map') ? b : null; },
      title: '서비스 지도',
      body: '브라우저, 웹 서버, AI 서버, DB, 사내 LLM, Elasticsearch, 파일 서버를 요청 흐름 순으로 놓고, 카드마다 호출 수·평균·p90·느린 원인 비율·에러율을 적습니다. 이 기록에서는 AI 서버 카드가 느린 원인 86.7%로 「문제」 표시입니다. 카드를 누르면 그 서비스에서 오래 걸린 구간과 요청이 나옵니다.',
    },
    {
      route: '#/skills',
      target: () => ($('#skList') && $('#skList').children.length ? [$('#skCats'), $('#skList')] : null),
      title: '스킬 추천',
      body: '업무 분류(문서 작성, 코드 리뷰, 테스트 등 10가지)를 고르면 공개 스킬 모음 사이트의 설치 수가 많은 순으로 스킬을 보여 줍니다. 목록은 12월 2일에 모은 82개입니다. 줄마다 있는 「이 스킬 점검」을 누르면 설치 전 점검으로 이어집니다.',
    },
    {
      route: '#/skills',
      target: () => ($('#demoSkPick') ? [$('.skc .vlh'), $('#skUrlForm'), $('#demoSkPick')].filter(shown) : null),
      title: '스킬 점검 시작',
      body: '외부 스킬을 설치하기 전에, 공개 GitHub 주소를 붙여 넣거나 zip 파일을 올리면 실행하지 않고 파일만 읽어 위험한 동작을 찾습니다. 이 데모에서는 미리 점검해 둔 스킬 3개를 골라 결과를 볼 수 있습니다.',
    },
    {
      route: '#/skills',
      ready: '#demoSkPick',
      prep: () => showSkill('#skResult .skcnt'),
      target: () => (/playwright-cli/.test(($('#skResult .sksum') || {}).textContent || '') ? [$('#skResult .sksum'), $('#skResult .skcnt'), $('#skResult .skauto')].filter(shown) : null),
      title: '점검 결과',
      body: 'Playwright CLI 스킬을 점검한 결과입니다. 파일 34개를 읽어 위험 중간 6건을 찾았고, 그중 설치하면 사람이 승인하지 않아도 실행되는 명령이 1개 있습니다(SKILL.md 의 allowed-tools 에 적힌 Bash 명령). 확인 없이 실행되는 것은 맨 위에 따로 모아 먼저 살펴보게 합니다.',
    },
    {
      route: '#/skills',
      ready: '#demoSkPick',
      prep: () => showSkill('#skResult .skfile'),
      target: () => $('#skResult .skfile'),
      title: '근거 확인',
      body: '찾은 항목마다 파일 이름, 줄 번호, 해당 코드와 이유가 붙습니다. 예를 들어 scripts/update.js 26번째 줄은 폴더를 통째로 지우는 코드라 지우는 경로를 확인하라고 알려 줍니다. 고치지는 않고, 설치할지는 읽어 본 사람이 정합니다.',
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
    // 안내가 넣은 목록 검색어는 거둔다(사용자가 바꾼 검색어는 그대로 둔다). LF·route 는 app.js 의 전역
    if (typeof LF !== 'undefined' && LF.q === QUERY) {
      LF.q = '';
      const b = $('#searchBox');
      if (b) b.value = '';
      if (location.hash.startsWith('#/traces') && typeof route === 'function') route();
    }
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
