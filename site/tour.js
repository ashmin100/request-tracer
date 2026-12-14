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
     target: 가리킬 요소(하나 또는 배열, 없으면 화면 가운데 카드) · more: 「자세히」를 펼치면 보이는 글 · note: 본문 아래 작은 글 */
  const STEPS = [
    {
      title: '느린 요청, 어디서 멈췄는지 찾아봐요',
      body: '12월 2일 개발 서버에서 기록한 요청 28건을 12배 빠르게 다시 재생하고 있어요. 그중 한 건의 원인을 함께 따라가 볼게요.',
      note: '안내를 보는 동안엔 재생을 멈춰요.',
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
      title: '같은 질문을 보낸 요청이 3건 있어요',
      body: '한 줄이 질문 한 번이에요. 「첨부 파일을 세 줄로」로 찾으면 3건이 남고, 22.4초 걸린 요청에 「저장 대기」가 붙어 있어요. 이 요청을 열어 볼게요.',
      more: '검색은 질문 내용과 요청 번호에서 찾아요. 원인 칸에는 원인 규칙 17개 중 걸린 것이 붙어요. 29.3초 요청은 「모델 서버 대기열」, 15.7초 요청은 저장 자체가 4.6초 걸린 「저장 대기」예요. 22.4초 요청은 저장에 15.1초가 걸려 셋 중 가장 길어요. 이 요청을 따라가 볼게요.',
    },
    {
      route: `#/trace/${TRACE}`,
      ready: '.tsum',
      prep: () => treeView('causes'),
      target: () => [$('.tsum'), $('.mini')].filter(Boolean),
      title: '22.4초 동안 구간 141개를 거쳤어요',
      body: '맨 위 줄에 전체 시간과 평소 시간(가운데값 21.0초)이 나와요. 아래 그림은 구간 141개를 시간순으로 펼친 거예요.',
      more: '평소 시간은 같은 경로로 들어온 요청 시간의 가운데값이에요. 비교할 기간과 묶음은 위쪽 「평소: 최근 7일 · 같은 구간 · 300건」에서 바꿔요. 서비스 2는 웹 서버와 AI 서버예요. 토큰 25.4k / 353 은 모델에 넣은 입력과 받은 출력이고, 입력 중 23.5k 는 모델 서버 캐시에서 읽었어요.',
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
      // 요약 도구 줄과 그 아래 하위 줄
      target: () => {
        const all = [...($('#rows') || {children: []}).children], i = all.findIndex(r => r.dataset.s === TOOL_SPAN);
        if (i < 0) return null;
        const d = depth(all[i]), out = [all[i]];
        for (let k = i + 1; k < all.length && depth(all[k]) > d; k++) out.push(all[k]);
        return out.length > 1 ? out : null;
      },
      title: '요약 도구 안에서 저장이 15초 걸렸어요',
      body: '요약 도구는 17.1초 걸렸는데 안쪽 모델 호출은 1.9초 만에 끝났어요. 나머지 15.1초는 사용량 저장(es.write) 막대가 차지해요.',
      more: '막대 하나가 구간 하나의 시작과 길이예요. 도구는 모델 호출이 끝난 뒤, 결과를 돌려주기 전에 사용량을 ES 에 저장해요(es.write). 이 막대가 15.1초예요.',
    },
    {
      route: `#/trace/${TRACE}`,
      ready: '.vtabs',
      prep: () => treeView('causes'),
      target: () => { const p = $('#p-causes'); return p && p.children.length ? [p.closest('.side').querySelector('.tabs'), p] : null; },
      title: '저장이 끝날 때까지 15초 기다렸어요',
      body: '원인 카드가 「저장 대기 15.08초」를 짚었어요. 도구 안 모델 호출이 끝난 뒤 ES 쓰기가 15.08초 걸렸고, 도구는 저장이 끝날 때까지 결과를 돌려주지 않았어요. 카드를 누르면 그 구간으로 가요.',
      more: '원인 카드는 규칙에 걸린 구간에 원인 이름과 근거 숫자를 붙여요. 이 카드는 도구 안 마지막 모델 호출이 끝난 뒤 도구가 끝날 때까지 15.08초가 걸렸고, 그 시간을 ES 쓰기(15.08초)가 채웠다는 뜻이에요. 아래 「외부 호출 대기」 카드는 모델 서버 응답을 310ms 기다린 것으로, 전체 시간에 비하면 작아요.',
    },
    {
      route: `#/trace/${TRACE}`,
      ready: '.vtabs',
      prep: () => { click(`#rows .r[data-s="${TOOL_SPAN}"]`); treeView('span'); },
      target: () => { const d = $('#spDist'); return d && d.querySelector('svg') ? d : null; },
      title: '평소의 3배 넘게 걸렸어요',
      body: '같은 구간의 최근 7일 기록은 보통 4.9초(p50), 느린 편이 16.5초(p90)인데 이번은 17.1초예요.',
      more: 'p50 은 기록을 시간순으로 줄 세웠을 때 가운데 값, p90 은 느린 쪽 10%가 시작되는 값이에요. 같은 이름(execute_tool summary) 구간의 최근 7일 기록 17건으로 그렸어요. 이번 17.1초는 그중 가장 느렸던 16.6초보다도 길어요.',
    },
    {
      route: `#/compare?ids=${CMP.join(',')}`,
      target: () => { const t = $('#view .scroll'); return t ? [t, t.nextElementSibling].filter(Boolean) : null; },
      title: '같은 질문도 회차마다 원인이 달라요',
      body: '이번 요청은 모델이 가장 빨랐는데도 ES 저장에 15.2초를 썼어요. 다른 회차는 ES 저장(6.1초)이나 메인 모델 호출(16.6초)에서 시간을 썼어요.',
      more: '구간을 준비·파싱·도구 안 LLM·ES 저장·메인 LLM·답 붙잡기로 묶어 회차마다 더했어요. 이번 요청은 도구 안 LLM 1.9초, 메인 LLM 3.3초로 셋 중 가장 짧고, ES 저장은 15.2초로 가장 길어요. 1회는 ES 저장이 6.1초, 3회는 모델 서버 대기열 때문에 도구 안 LLM 8.4초·메인 LLM 16.6초였어요.',
    },
    {
      route: '#/errors',
      target: () => ($('#egs .eg') ? [$('#efil'), $('#egs'), $('#edet')].filter(shown) : null),
      title: '비슷한 오류는 한데 모아 보여 줘요',
      body: '같은 종류 오류를 묶고, 어느 구간 오류가 요청 실패로 번졌는지 경로로 보여 줘요. 도구가 실패를 결과 글로 넘긴 경우도 「결과로 넘김」으로 따로 표시해요.',
      more: '메시지의 숫자·경로만 다른 오류는 같은 종류로 묶어요. 이 기록엔 4종 7건이 있어요. agent.run 3건은 「결과로 넘김」이에요. 도구 오류를 예외로 던지지 않고 결과 글로 넘겨 에이전트가 계속 진행한 경우라, 화면엔 오류가 안 보이고 시간만 길어져요. 오류 경로는 같은 길로 번진 건수와 함께 보여요.',
    },
    {
      route: '#/security',
      target: () => $('.sec > :first-child:not(.loading)'),
      title: '회사 밖으로 나간 호출과 민감한 값을 세요',
      body: '요청마다 외부 호출과 이메일·전화번호 같은 값을 세어 위험 등급을 매겨요. 이 기록엔 외부 호출이 없었고, 저장 전에 가린 값이 12건이에요.',
      more: '회사 밖 호출은 외부 AI 모델에 보낸 요청, 웹 검색, 웹 페이지 읽기를 세요. 위험 등급은 회사 밖으로 나갔는지와 민감한 값이 있었는지 두 가지로 정해요. 가린 값 12건은 모두 한 요청에서 나왔고 회사 안에서만 처리돼 그 요청은 「중간」, 나머지 27건은 「낮음」이에요. 값 자체는 남기지 않고 개수만 세요.',
    },
    {
      route: '#/map',
      target: () => { const b = $('#mpBody'); return b && b.querySelector('#map') ? b : null; },
      title: '어느 서비스가 느린지 한눈에 봐요',
      body: '서비스를 요청 흐름 순으로 놓고 카드마다 호출 수·p90·에러율을 적어요. 이 기록에선 AI 서버 카드의 에러율이 13.3%라 「문제」로 표시돼요. 느린 원인이 잡힌 요청도 86.7%예요.',
      more: '에러율 5% 이상이면 「문제」, 1% 이상이거나 느린 원인이 잡힌 요청이 20% 이상이면 「주의」로 표시해요. 사내 모델·ES·파일 서버·DB 처럼 직접 추적하지 않는 곳은 부른 쪽 기록으로 카드를 만들어요. 카드를 누르면 그 서비스에서 오래 걸린 구간과 요청이 나와요.',
    },
    {
      route: '#/deps',
      target: () => { const k = $('#dpKpis'); return k && k.children.length ? k : null; },
      title: '쓰고 있는 패키지의 취약점도 봐요',
      body: '추적 기록과 별개로, 저장소의 uv.lock 을 OSV 공개 취약점 자료와 맞춰 봐요. 이 저장소는 패키지 254개 중 14개에 보안 공지가 걸려 있어요.',
      more: 'OSV 는 구글이 운영하는 공개 취약점 자료 모음이에요. Deep Cowork AI 서버 develop_104 의 커밋 0b10e381 에 있는 uv.lock 에서 패키지를 읽어(실행용 250개, 개발용 포함 254개), 버전마다 공지 범위에 드는지 비교해요. 보안 공지는 163건이고, 설치 버전이 잠금 파일과 다른 패키지 24개는 따로 알려 줘요.',
    },
    {
      // 공지가 가장 많은 직접 의존 패키지. 주소의 pkg 로 열면 deps.js 가 오른쪽 칸에 자세히를 그린다
      route: '#/deps?pkg=pillow',
      target: () => ((($('#dpSide .dp-dh b') || {}).textContent || '') === 'pillow' ? $('#dpSide') : null),
      title: '고쳐진 버전과 영향 범위를 같이 봐요',
      body: 'pillow 는 직접 쓰는 패키지이고 코드 12곳에서 import 해요. 공지마다 고쳐진 버전이 나오고, 이 패키지를 요구하는 패키지도 함께 보여요.',
      more: 'pillow 10.4.0 에는 공지 54건(CRITICAL 4·HIGH 34·MODERATE 16)이 걸려 있고, 공지의 수정 버전 중 가장 높은 13.0.0 이상을 권장 목표로 보여 줘요. 오른쪽 「이 패키지를 요구하는 것」에는 우리 프로젝트와 함께 docling·easyocr·matplotlib 같은 패키지가 나와요.',
    },
    {
      route: '#/skills',
      target: () => ($('#skList') && $('#skList').children.length ? [$('#skCats'), $('#skList')] : null),
      title: '업무에 맞는 스킬을 골라 봐요',
      body: '업무 분류를 고르면 공개 스킬 모음 사이트에서 설치가 많은 순으로 보여 줘요(12월 2일 기준 82개). 「이 스킬 점검」을 누르면 바로 점검으로 넘어가요.',
    },
    {
      route: '#/skills',
      target: () => ($('#demoSkPick') ? [$('.skc .vlh'), $('#skUrlForm'), $('#demoSkPick')].filter(shown) : null),
      title: '설치하기 전에 위험한 줄을 찾아요',
      body: 'GitHub 주소를 넣거나 zip 을 올리면, 실행하지 않고 파일만 읽어 점검해요. 데모에선 미리 점검해 둔 스킬 3개를 골라 볼 수 있어요.',
    },
    {
      route: '#/skills',
      ready: '#demoSkPick',
      prep: () => showSkill('#skResult .skcnt'),
      target: () => (/playwright-cli/.test(($('#skResult .sksum') || {}).textContent || '') ? [$('#skResult .sksum'), $('#skResult .skcnt'), $('#skResult .skauto')].filter(shown) : null),
      title: '확인 없이 실행되는 명령부터 보여 줘요',
      body: 'Playwright CLI 스킬은 파일 36개에서 위험 중간 8건이 나왔어요. 그중 3개는 사람이 승인하지 않아도 실행되는 명령이라 맨 위에 따로 모았어요.',
      more: '점검 규칙 29개로, 파일 지우기·원격에 올리기·확인 없는 실행 같은 위험한 모양과 맞는 줄을 찾는 패턴 검사예요. 이 스킬의 8건은 확인 없이 실행되는 명령 3건, 파일을 지우는 코드 3건, 원격 저장소에 올리는 지시 2건이에요. 확인 없이 실행되는 3개는 SKILL.md 의 allowed-tools 에 적힌 Bash 명령이에요.',
    },
    {
      route: '#/skills',
      ready: '#demoSkPick',
      prep: () => showSkill('#skResult .skfile'),
      target: () => $('#skResult .skfile'),
      title: '어느 파일 몇째 줄인지 근거를 붙여요',
      body: '항목마다 파일·줄 번호·코드·이유가 나와요. 고치지는 않고, 설치할지는 읽어 본 사람이 정해요.',
      more: '점검은 파일을 실행하거나 설치하지 않고 내용만 읽어요. 패턴 검사라 문장을 바꿔 쓴 지시는 놓칠 수 있고, 결과가 없다고 안전하다는 뜻은 아니에요. 그래서 판정 대신 근거를 보여 주고, 확인 없이 실행되는 항목부터 직접 읽어 보길 권해요.',
      note: '오른쪽 아래 「튜토리얼 다시 보기」로 언제든 다시 볼 수 있어요.',
    },
  ];

  /* ---------- 화면 조각 ---------- */
  let idx = -1, token = 0, raf = 0, cur = null, glide = 0, back = null; // back: 안내를 열기 전 포커스
  let moreOpen = false; // 「자세히」를 한 번 펼치면 다음 단계에서도 펼쳐 둔다
  const ui = document.createElement('div');
  ui.className = 'tour';
  ui.hidden = true;
  ui.innerHTML = `<div class="tour-block"></div><div class="tour-block"></div><div class="tour-block"></div><div class="tour-block"></div>
    <div class="tour-hole"></div>
    <div class="tour-card" role="dialog" aria-modal="true" aria-labelledby="tourTitle" aria-describedby="tourBody">
      <div class="tour-head"><span class="tour-count"></span><button type="button" class="tour-x" aria-label="닫기">×</button></div>
      <div class="tour-in"><h2 id="tourTitle"></h2><p id="tourBody"></p><details class="tour-more"><summary>자세히</summary><p></p></details><p class="tour-note"></p></div>
      <div class="tour-foot">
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
  // 카드: 아래 → 위 → 오른쪽 → 왼쪽 순으로 화면 안에 들어가는 첫 자리. 다 안 맞으면(「자세히」를 펼쳐 길어진 경우 등)
  // 대상 아래·위 중 넓은 쪽에 높이를 줄여 두고 카드 안에서 스크롤한다. 그것도 좁으면 오른쪽 아래 구석. 좁은 화면은 CSS 가 아래 시트로 둔다
  const MIN_FIT = 220; // 높이를 줄여 둘 때 남겨야 하는 최소 높이
  function placeCard(h) {
    if (narrow.matches) { card.style.left = card.style.top = card.style.maxHeight = ''; return; }
    const w = card.offsetWidth, ph = card.scrollHeight + 2, W = innerWidth, H = innerHeight, top = topEdge() + EDGE; // + 2: 위아래 테두리
    const clampX = x => Math.min(Math.max(x, EDGE), W - w - EDGE), clampY = y => Math.min(Math.max(y, top), H - ph - EDGE);
    let p = null, maxH = '';
    if (h) {
      const tries = [[clampX(h.l), h.b + GAP], [clampX(h.l), h.t - GAP - ph], [h.r + GAP, clampY(h.t)], [h.l - GAP - w, clampY(h.t)]];
      p = tries.find(([x, y]) => x >= EDGE && y >= top && x + w <= W - EDGE && y + ph <= H - EDGE);
      if (!p) {
        const below = H - EDGE - (h.b + GAP), above = h.t - GAP - top;
        if (Math.max(below, above) >= MIN_FIT) {
          maxH = `${Math.floor(Math.max(below, above))}px`;
          p = below >= above ? [clampX(h.l), h.b + GAP] : [clampX(h.l), top];
        }
      }
    }
    card.style.maxHeight = maxH;
    if (!p) p = h ? [W - w - EDGE * 2, H - card.offsetHeight - EDGE * 2] : [(W - w) / 2, (H - card.offsetHeight) / 2];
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
    const more = q('.tour-more');
    more.hidden = !s.more;
    more.querySelector('p').textContent = s.more || '';
    more.open = moreOpen;
    q('.tour-count').textContent = `${i + 1} / ${STEPS.length}`;
    q('.tour-prev').textContent = i === 0 ? '닫기' : '이전';
    q('.tour-next').textContent = i === 0 ? '시작하기' : last ? '직접 둘러보기' : '다음';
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
  q('.tour-more').addEventListener('toggle', e => { moreOpen = e.target.open; });
  again.addEventListener('click', start);
  window.addEventListener('keydown', e => {
    if (idx < 0 || e.altKey || e.ctrlKey || e.metaKey) return;
    if (e.key === 'Tab') { // 안내 중에는 포커스가 카드의 버튼·「자세히」 안에서만 돈다
      const fs = [...card.querySelectorAll('button, summary')].filter(shown), i = fs.indexOf(document.activeElement), n = fs.length;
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
