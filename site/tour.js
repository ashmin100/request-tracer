/* 정적 데모 단계별 안내(튜토리얼). app.js 는 그대로 두고 화면 위에 덧씌운다.
   처음 열면 한 번 자동으로 시작하고(본 것은 localStorage 에 기억), 오른쪽 아래 버튼으로 다시 본다.
   단계마다 해시 경로로 옮겨 가리킬 요소가 그려질 때까지 기다린 뒤, 그 둘레만 밝게 두고 말풍선을 띄운다.
   대표 요청 id 는 data/manifest.json 의 tour 에서 읽고, 값이 없는 단계는 건너뛴다.
   scripts/build_site_demo.py 가 index.html 에 끼워 넣는다. 이 파일은 빌드가 덮어쓰지 않는다. */
'use strict';
(() => {
  const SEEN = 'reqtrace.tour.seen';
  const WAIT_MS = 5000; // 가리킬 요소를 기다리는 시간. 넘으면 화면 제목을 가리킨다
  const PAD = 6; // 밝게 두는 칸의 여유
  const GAP = 12; // 말풍선과 대상 사이
  const EDGE = 16; // 말풍선과 화면 가장자리 사이

  const $ = s => document.querySelector(s);
  const $$ = s => [...document.querySelectorAll(s)];
  const shown = el => !!el && el.getClientRects().length > 0;
  const click = s => { const el = $(s); if (el) el.click(); };
  const sleep = ms => new Promise(r => setTimeout(r, ms));
  const storage = (op, v) => { try { return op === 'get' ? localStorage.getItem(SEEN) : localStorage.setItem(SEEN, v); } catch (e) { return null; } };

  // 요청 한 건 화면을 실행 트리로 되돌리고, 오른쪽 칸의 탭을 고른다. 이전 단계로 돌아와도 같은 화면이 되게 한다
  const treeView = tab => {
    const t = $('.vtabs button[data-vw=tree]');
    if (t && t.getAttribute('aria-selected') !== 'true') t.click();
    if (tab) click(`.tabs button[data-p=${tab}]`);
  };
  const causeCard = () => $$('#p-causes .cause[data-s]').find(c => !c.classList.contains('pc') && !c.classList.contains('sub'));
  const withHead = el => (el ? [el.previousElementSibling, el].filter(shown) : null);

  /* ---------- 단계 ----------
     need: manifest 로 이 단계를 보일지(없으면 건너뜀) · route: 옮길 해시 · ready: prep 전에 기다릴 선택자
     prep: 화면 상태 맞추기 · target: 가리킬 요소(하나 또는 배열, 없으면 null) · alt: target 을 못 찾았을 때
     act: 이 선택자에 맞는 요소를 누르면 다음 단계로(「직접 눌러 보세요」) */
  const trace = m => `#/trace/${m.tour.slow}`;
  const STEPS = [
    {
      title: 'Tracer 둘러보기',
      body: 'Tracer 는 AI 채팅 서비스에 들어온 요청이 어디서 시간을 쓰고 어디서 막혔는지 보여 주는 화면입니다. 여기서 요청은 사용자가 질문을 한 번 보낼 때 생기는 처리 한 건을 말합니다. 주요 화면을 차례로 짚어 볼 테니 「다음」(키보드 →)으로 넘기고, 그만 보려면 「건너뛰기」(Esc)를 누르세요.',
    },
    {
      route: () => '#/traces',
      target: () => { const h = $('.lstwrap thead'); return h ? [h, ...$$('.lstwrap tr.row').slice(0, 4)] : null; },
      title: '요청 목록',
      body: '요청 한 건이 한 줄입니다. 언제 시작했는지, 답이 나오기까지 걸린 시간, 모델이 읽고 쓴 글의 양(토큰: AI 모델이 글을 세는 단위), 느려진 원인을 찾았는지가 함께 나와 어느 요청부터 볼지 바로 고를 수 있습니다. 원인 칸의 빨간 표시에 마우스를 올리면 원인 이름이 보입니다.',
    },
    {
      route: () => '#/traces',
      target: () => { const h = $('#hist'); return h ? [h.previousElementSibling, h, h.nextElementSibling].filter(shown) : null; },
      act: '#hist button',
      title: '응답 시간 분포',
      body: '막대 하나는 답이 나오기까지 걸린 시간이 비슷한 요청들의 묶음이고, 막대가 높을수록 요청이 많습니다. 막대의 빨간 부분은 그중 느려진 원인을 찾은 요청이라, 오래 걸린 쪽에 문제가 몰렸는지 한눈에 보입니다. 막대 하나를 눌러 보세요. 그 시간대 요청만 아래 목록에 남습니다.',
    },
    {
      need: m => m.tour.in_progress,
      route: () => '#/traces',
      ready: '#lfil',
      prep: () => click('#lfil button[data-clear=bin]'),
      target: m => $(`tr.row[data-trace="${m.tour.in_progress}"]`),
      title: '진행 중인 요청',
      body: '「진행 중」 표시가 붙은 줄은 이 기록을 뜬 순간 아직 답이 끝나지 않았던 요청입니다. 끝나기 전에도 열어서 지금까지 진행된 단계를 볼 수 있고, 실제 설치본에서는 끝날 때까지 몇 초마다 새로 그립니다.',
    },
    {
      need: m => m.tour.slow,
      route: () => '#/traces',
      ready: '#lfil',
      prep: () => click('#lfil button[data-clear=bin]'), // 앞 단계에서 고른 응답 시간대를 풀어 이 요청이 보이게 한다
      target: m => $(`tr.row[data-trace="${m.tour.slow}"]`),
      act: 'tr.row td:not(.ck)',
      title: '가장 오래 걸린 요청',
      body: '이 기록에서 답이 나오기까지 가장 오래 걸린 요청입니다. 열면 요청 안의 어느 단계에서 시간이 걸렸는지 나눠 볼 수 있습니다. 이 줄을 눌러 열어 보세요.',
    },
    {
      need: m => m.tour.slow,
      route: trace,
      ready: '.vtabs',
      prep: () => treeView('causes'),
      target: () => { const p = $('#p-causes'); return p && p.children.length ? [p.closest('.side').querySelector('.tabs'), p] : null; },
      title: '원인 카드',
      body: '오른쪽 카드는 Tracer 가 이 요청에서 찾아낸 느려진 이유입니다. 미리 정해 둔 점검 기준(예: 모델이 첫 글자를 내놓기까지 너무 오래 걸림)에 걸린 것마다 카드가 하나씩 생기고, 무엇이 문제였는지와 그 근거가 된 숫자가 적혀 있습니다. 카드 왼쪽 띠가 빨간색이면 심각한 것, 노란색이면 보통, 회색이면 가벼운 것입니다.',
    },
    {
      need: m => m.tour.slow,
      route: trace,
      ready: '.vtabs',
      prep: () => treeView('causes'),
      target: causeCard,
      act: '.cause',
      title: '원인이 생긴 단계로 이동',
      body: '카드를 눌러 보세요. 그 원인이 생긴 단계가 왼쪽 목록에서 골라지고, 오른쪽에는 그 단계의 자세한 내용이 나옵니다. 문제가 요청 흐름의 어디에서 생겼는지 바로 찾아갈 수 있습니다.',
    },
    {
      need: m => m.tour.slow,
      route: trace,
      ready: '.vtabs',
      prep: () => treeView(),
      target: () => { const r = $('#rows'); return r && r.children.length ? [$('.thead'), r].filter(shown) : null; },
      act: '#rows .cr[data-tog]',
      title: '실행 트리',
      body: '실행 트리는 요청 하나를 처리하면서 거친 단계(화면에서는 「구간」이라고 부릅니다)를 순서대로 늘어놓은 것입니다. 서버 처리, 모델 호출(AI 모델에게 글을 보내 답을 받는 일), 도구 실행, 문서 검색 같은 단계가 한 줄씩, 걸린 시간만큼의 막대로 나옵니다. 처음에는 큰 흐름만 펼쳐 두었으니 줄 앞의 ▸ 를 눌러 접힌 세부 단계를 펼쳐 보세요(줄 끝의 +숫자가 접힌 단계 수입니다).',
    },
    {
      need: m => m.tour.slow,
      route: trace,
      ready: '#p-causes',
      prep: () => {
        treeView();
        const c = causeCard(); // 원인이 걸린 단계를 고르면 오른쪽이 구간 상세로 바뀐다
        if (c) c.click(); else click('.tabs button[data-p=span]');
      },
      target: () => { const d = $('#spDist'); return d && !d.hidden && d.children.length ? d : null; },
      alt: () => $('#p-span'),
      title: '평소와 비교한 시간',
      body: '이 그림은 예전 요청들에서 같은 단계가 걸린 시간을 모아 막대로 쌓은 것이고, 굵은 세로선이 이번 요청의 그 단계입니다. 점선 두 개 중 왼쪽(p50)은 예전 요청의 절반이 이보다 빨랐던 시간, 오른쪽(p90)은 열 번 중 아홉 번이 이보다 빨랐던 시간입니다. 세로선이 오른쪽 점선보다 더 오른쪽이면 평소보다 확실히 느렸던 것이고, 그때는 세로선이 빨간색이 됩니다.',
    },
    {
      need: m => m.tour.slow,
      route: trace,
      ready: '.vtabs',
      prep: () => treeView(),
      target: () => $('.vtabs button[data-vw=chat]'),
      act: '.vtabs button[data-vw=chat]',
      title: '대화처럼 보기',
      body: '같은 요청을 대화 형태로 다시 볼 수 있습니다. 모델에게 무엇을 보냈고 무엇을 돌려받았는지 읽으려면 이쪽이 편합니다. 「대화처럼 보기」를 눌러 보세요.',
    },
    {
      need: m => m.tour.slow,
      route: trace,
      ready: '.vtabs',
      prep: () => { const c = $('#convo'); if (c && c.hidden) click('.vtabs button[data-vw=chat]'); },
      target: () => { const xs = $$('#convo .cv > *').filter(shown).slice(0, 4); return xs.length ? xs : null; },
      title: '대화 흐름',
      body: '사용자 질문 → 모델의 응답 → 모델이 부른 도구와 그 결과 → 최종 답 순서로 보여 줍니다. 답이 이상할 때 어느 단계에서 엇나갔는지 따라가 볼 수 있습니다. 긴 내용은 접혀 있고 「더 보기」로 펼칩니다.',
    },
    {
      need: m => m.tour.precheck_blocked,
      route: m => `#/trace/${m.tour.precheck_blocked}`,
      ready: '.vtabs',
      prep: () => treeView('causes'),
      target: () => $('#p-causes .cause.pc'),
      title: '사전 검사에 걸린 요청',
      body: '질문을 모델에게 보내기 전에 금지어와 개인정보(전화번호, 주민등록번호 모양 등)가 들어 있는지 검사한 결과가 원인 탭 맨 위 카드로 나옵니다. 이 요청은 검사에 걸려 막혔습니다. 카드에는 걸린 금지어와 개인정보 종류별 개수만 보이고, 개인정보 값 자체는 남기지 않습니다.',
    },
    {
      route: () => '#/errors',
      target: () => $('#efil'),
      title: '오류 화면',
      body: '요청을 처리하다 난 오류를 같은 종류끼리 묶어, 몇 번 났고 언제 몰렸는지 보여 줍니다. 위 칸에서 어느 서비스(요청을 나눠 맡아 처리하는 프로그램 하나하나)에서 났는지, 어느 단계에서 났는지(도구, 모델 호출, 문서 검색, 파일 변환 등), 어떻게 처리됐는지로 골라 볼 수 있습니다.',
    },
    {
      route: () => '#/errors',
      target: () => $$('#egs .eg').find(e => e.querySelector('.swal:not(.cnl)')) || null,
      alt: () => $('#efil button[data-how=swallowed]'),
      act: '.eg',
      title: '결과로 넘긴 오류',
      body: '「결과로 넘김」 표시가 붙은 묶음은 도구가 실패했는데도 실패로 알리지 않고, 오류 내용을 결과 글에 적어 모델에게 넘긴 경우입니다. 요청은 끝까지 진행돼 겉으로는 오류가 보이지 않지만 답이 틀리거나 늦어질 수 있어 여기서 따로 모아 보여 줍니다. 묶음을 눌러 보세요. 오른쪽에 자동 분석과 이 오류가 난 요청이 나옵니다.',
    },
    {
      need: m => m.tour.hidden_tool_failure,
      route: m => `#/trace/${m.tour.hidden_tool_failure}`,
      ready: '.vtabs',
      prep: () => treeView('causes'),
      target: () => $$('#p-causes .cause[data-s]').find(c => /^R11$/.test((c.querySelector('.rid') || {}).textContent || '')) || null,
      title: '오류를 결과로 넘긴 요청',
      body: '이런 요청을 열면 원인 카드에 「도구가 오류를 결과로 넘김」이 나옵니다. 겉으로는 정상으로 끝난 요청이지만, 어느 도구에서 무엇이 잘못됐는지 카드의 근거로 확인할 수 있습니다.',
    },
    {
      route: () => '#/security',
      target: () => $('#view .pad > :first-child'),
      title: '데이터 보안',
      body: '요청을 처리하면서 데이터가 회사 밖(외부 AI 모델, 웹 검색 등)으로 나간 호출을 모아 보는 화면입니다. 어디로 얼마나 나갔는지와 위험 정도를 확인해, 사내 자료가 밖으로 새지 않았는지 점검할 수 있습니다.',
    },
    {
      route: () => '#/map',
      target: () => withHead($('#map svg') && $('#map')),
      title: '서비스 지도',
      body: '요청을 나눠 맡는 서비스를 원으로, 한 서비스가 다른 서비스를 부른 관계를 화살표로 그렸습니다. 원 둘레의 빨간 부분은 그 서비스에서 느려진 원인을 찾은 비율이고 화살표 위 숫자는 평균 걸린 시간과 부른 횟수라, 어느 서비스에서 느려지는지 먼저 짚을 수 있습니다. 원을 누르면 그 서비스의 요청만 요청 목록에 남습니다.',
    },
    {
      need: m => (m.compare || []).length,
      route: m => `#/compare?ids=${m.compare[0].ids.map(encodeURIComponent).join(',')}`,
      target: () => ($('#view .pad table') ? $('#view .pad') : null),
      title: '회차 비교',
      body: '같은 질문을 여러 번 보낸 요청을 한 줄씩(한 번 보낸 것이 한 회차) 나란히 놓고 단계별로 걸린 시간을 비교합니다. 칸이 진한 빨간색일수록 그 단계에서 가장 빨랐던 회차보다 오래 걸린 것이라, 회차마다 시간이 달라진 까닭이 어느 단계인지 바로 보입니다. 요청 목록 왼쪽 「비교」 칸에 체크해 비교할 요청을 직접 고를 수도 있습니다.',
    },
    {
      route: () => '#/skills',
      target: () => ($('#demoSkPick') ? [$('.skc .vlh'), $('#skUrlForm'), $('#demoSkPick')].filter(shown) : null),
      act: '#demoSkPick button',
      title: '스킬 점검',
      body: '스킬은 AI 도우미(에이전트)에 덧붙여 새 일을 하게 하는 기능 묶음입니다. 인터넷에서 받은 스킬을 설치하기 전에 저장소 주소나 zip 파일을 넣으면, 실행하지 않고 파일만 읽어서 위험한 부분을 찾아 줍니다. 미리 점검해 둔 스킬 버튼 하나를 눌러 보세요.',
    },
    {
      route: () => '#/skills',
      ready: '#demoSkPick button',
      prep: () => { if (!$('#skResult .sksum')) click('#demoSkPick button'); },
      target: () => { const xs = $$('#skResult > *').filter(shown).slice(0, 3); return $('#skResult .sksum') ? xs : null; },
      title: '점검 결과',
      body: '위험도가 높음, 중간, 낮음인 항목이 각각 몇 개인지, 설치하면 사람 확인 없이 저절로 실행되는 설정이 있는지, 파일마다 어떤 위험이 있는지 나옵니다. 설치해도 될지 판단할 때 무엇부터 살펴볼지 알려 주고, 고칠지는 사용하는 사람이 정합니다.',
    },
    {
      route: () => '#/skills',
      target: () => ($('#skList .ski') ? [$('.skr .vlh'), $('#skCats'), $('#skSearch'), $('#skList .ski')].filter(shown) : null),
      title: '업무별 추천',
      body: '업무별로 많이 쓰이는 스킬을 설치 수가 많은 순서로 추천합니다. 위의 업무 버튼으로 골라 보고, 「이 스킬 점검」을 누르면 왼쪽에서 바로 점검합니다.',
    },
    {
      target: () => $('#demoPicks'),
      title: '상세가 담긴 요청',
      body: '이 화면은 실제 개발 서버 기록을 떠 둔 정적 데모(새 요청이 들어오지 않는 기록 화면)라, 자세한 기록은 일부 요청에만 담았습니다. 위의 「상세가 담긴 요청」을 누르면 열어 볼 수 있는 요청이 나옵니다. 이 안내는 오른쪽 아래 「튜토리얼 다시 보기」로 언제든 다시 볼 수 있습니다.',
    },
  ];

  /* ---------- 화면 조각 ---------- */
  let M = {tour: {}, compare: []};
  let steps = [], idx = -1, token = 0, raf = 0, cur = null;
  const ui = document.createElement('div');
  ui.className = 'tour';
  ui.hidden = true;
  ui.innerHTML = `<div class="tour-shade"></div><div class="tour-shade"></div><div class="tour-shade"></div><div class="tour-shade"></div>
    <div class="tour-cover"></div><div class="tour-ring"></div>
    <div class="tour-pop" role="dialog" aria-modal="true" aria-labelledby="tourTitle" aria-describedby="tourBody">
      <span class="tour-act">직접 눌러 보세요</span>
      <h2 id="tourTitle"></h2><p id="tourBody"></p>
      <div class="tour-foot"><span class="tour-count"></span><button type="button" class="lnk tour-skip">건너뛰기</button>
        <span class="tour-sp"></span><button type="button" class="btn tour-prev">이전</button><button type="button" class="btn pri tour-next">다음</button></div>
    </div>`;
  const again = document.createElement('button');
  again.type = 'button';
  again.className = 'tour-again';
  again.textContent = '튜토리얼 다시 보기';
  const [shT, shB, shL, shR] = ui.querySelectorAll('.tour-shade');
  const cover = ui.querySelector('.tour-cover'), ring = ui.querySelector('.tour-ring'), pop = ui.querySelector('.tour-pop');
  const q = s => ui.querySelector(s);

  const topEdge = () => { const b = $('.demo-banner'); return b ? Math.max(b.getBoundingClientRect().bottom, 0) : 0; };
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
  function holeRect(els) {
    const rs = els.filter(shown).map(visibleRect).filter(x => x.r > x.l && x.b > x.t);
    if (!rs.length) return null;
    const u = {l: Math.min(...rs.map(x => x.l)), t: Math.min(...rs.map(x => x.t)), r: Math.max(...rs.map(x => x.r)), b: Math.max(...rs.map(x => x.b))};
    const top = els.some(e => e.closest('.demo-banner')) ? 0 : topEdge(); // 안내 줄 밑에 가려진 부분은 뺀다
    const h = {l: Math.max(u.l - PAD, 0), t: Math.max(u.t - PAD, top), r: Math.min(u.r + PAD, innerWidth), b: Math.min(u.b + PAD, innerHeight)};
    return h.r - h.l > 4 && h.b - h.t > 4 ? h : null;
  }
  const box = (el, l, t, w, h) => Object.assign(el.style, {left: `${l}px`, top: `${t}px`, width: `${Math.max(w, 0)}px`, height: `${Math.max(h, 0)}px`});
  function drawHole(h) {
    const W = innerWidth, H = innerHeight;
    if (!h) { box(shT, 0, 0, W, H); [shB, shL, shR, cover, ring].forEach(e => box(e, 0, 0, 0, 0)); return; }
    box(shT, 0, 0, W, h.t); box(shB, 0, h.b, W, H - h.b);
    box(shL, 0, h.t, h.l, h.b - h.t); box(shR, h.r, h.t, W - h.r, h.b - h.t);
    box(cover, h.l, h.t, h.r - h.l, h.b - h.t); box(ring, h.l, h.t, h.r - h.l, h.b - h.t);
  }
  // 말풍선: 아래 → 위 → 오른쪽 → 왼쪽 순으로 화면 안에 들어가는 첫 자리. 없으면 오른쪽 아래 구석
  function placePop(h) {
    const w = pop.offsetWidth, ph = pop.offsetHeight, W = innerWidth, H = innerHeight, top = topEdge() + EDGE;
    const clampX = x => Math.min(Math.max(x, EDGE), W - w - EDGE), clampY = y => Math.min(Math.max(y, top), H - ph - EDGE);
    let p = null;
    if (h) {
      const tries = [[clampX(h.l), h.b + GAP], [clampX(h.l), h.t - GAP - ph], [h.r + GAP, clampY(h.t)], [h.l - GAP - w, clampY(h.t)]];
      p = tries.find(([x, y]) => x >= EDGE && y >= top && x + w <= W - EDGE && y + ph <= H - EDGE);
    }
    if (!p) p = h ? [W - w - EDGE * 2, H - ph - EDGE * 2] : [(W - w) / 2, (H - ph) / 2];
    pop.style.left = `${Math.round(p[0])}px`;
    pop.style.top = `${Math.round(p[1])}px`;
  }
  function frame() {
    if (idx < 0) return;
    if (cur && cur.find) {
      const els = resolve(cur.find());
      if (els) cur.els = els; // 화면이 다시 그려져(5초 새로고침 등) 요소가 바뀌어도 따라간다
      else if (!(cur.els || []).some(e => e.isConnected)) cur.els = resolve($('.crumb')); // 다시 그린 화면에 대상이 없으면 제목 줄
    }
    const h = cur && cur.els ? holeRect(cur.els) : null;
    drawHole(h);
    placePop(h);
    raf = requestAnimationFrame(frame);
  }
  // 보이는 요소만. 불러오는 중 자리(.loading)는 대상이 아니다
  const resolve = v => { const xs = (Array.isArray(v) ? v : [v]).filter(e => shown(e) && !e.classList.contains('loading')); return xs.length ? xs : null; };

  async function waitFor(fn, my, ms = WAIT_MS) {
    for (const end = Date.now() + ms; Date.now() < end; await sleep(100)) {
      if (my !== token) return null;
      const els = resolve(fn(M));
      if (els) return els;
    }
    return null;
  }
  function bringIntoView(els) {
    const h = holeRect(els), r = els.map(e => e.getBoundingClientRect());
    const t = Math.min(...r.map(x => x.top)), b = Math.max(...r.map(x => x.bottom));
    const lo = topEdge() + EDGE, hi = innerHeight - EDGE;
    if (h && t >= lo && b <= hi) return;
    window.scrollBy(0, b - t <= hi - lo ? (t + b) / 2 - (lo + hi) / 2 : t - lo);
  }
  const here = route => (route.includes('?') ? location.hash === route : location.hash.split('?')[0] === route);

  async function go(i) {
    if (i >= steps.length) { end(); return; }
    i = Math.max(i, 0);
    const my = ++token, s = steps[i];
    idx = i;
    cur = null;
    pop.hidden = true;
    if (s.route && !here(s.route(M))) location.hash = s.route(M);
    if (s.ready) await waitFor(() => $(s.ready), my);
    if (my !== token) return;
    if (s.prep) { s.prep(); await sleep(150); }
    let els = s.target ? await waitFor(s.target, my) : null, find = s.target ? () => s.target(M) : () => null;
    if (my !== token) return;
    const found = !!els || !s.target; // 대상이 없는 단계는 화면 가운데에 띄운다 // 못 찾으면 대신 가리킬 곳(alt), 그것도 없으면 화면 제목 줄
    if (!els && s.target) {
      find = s.alt && resolve(s.alt()) ? s.alt : () => $('.crumb');
      els = resolve(find());
    }
    cur = {step: s, els, find, done: false, act: !!s.act && found};
    if (els) bringIntoView(els);
    q('#tourTitle').textContent = s.title;
    q('#tourBody').textContent = s.body;
    q('.tour-count').textContent = `${i + 1} / ${steps.length}`;
    q('.tour-prev').disabled = i === 0;
    q('.tour-next').textContent = i === steps.length - 1 ? '마치기' : '다음';
    q('.tour-act').hidden = !cur.act;
    ui.classList.toggle('tour-live', !!cur.act);
    pop.hidden = false;
    q('.tour-next').focus({preventScroll: true});
  }
  function start() {
    steps = STEPS.filter(s => !s.need || s.need(M));
    storage('set', '1');
    ui.hidden = false;
    again.hidden = true;
    idx = 0;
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
    again.hidden = false;
    storage('set', '1');
  }

  q('.tour-next').addEventListener('click', () => go(idx + 1));
  q('.tour-prev').addEventListener('click', () => go(idx - 1));
  q('.tour-skip').addEventListener('click', end);
  again.addEventListener('click', start);
  // 「직접 눌러 보세요」: 밝게 둔 요소 안의 act 를 누르면 화면이 반응할 틈을 두고 다음 단계로
  document.addEventListener('click', e => {
    if (idx < 0 || !cur || !cur.act || cur.done) return;
    const hit = e.target.closest && e.target.closest(cur.step.act);
    if (!hit || !(cur.els || []).some(el => el.contains(hit) || hit.contains(el))) return;
    cur.done = true;
    const my = token;
    setTimeout(() => { if (my === token) go(idx + 1); }, 700);
  }, true);
  window.addEventListener('keydown', e => {
    if (idx < 0) return;
    if (e.key === 'ArrowRight') go(idx + 1);
    else if (e.key === 'ArrowLeft') { if (idx > 0) go(idx - 1); }
    else if (e.key === 'Escape') end();
    else return;
    e.preventDefault();
    e.stopPropagation();
  }, true);

  document.body.append(ui, again);
  fetch('data/manifest.json').then(r => (r.ok ? r.json() : null)).catch(() => null).then(m => {
    if (m) M = {...m, tour: m.tour || {}, compare: m.compare || []};
    if (storage('get') !== '1') start();
  });
})();
