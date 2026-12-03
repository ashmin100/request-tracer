/* 정적 데모를 다른 페이지의 iframe 안에 화면 하나로 넣을 때 쓰는 모드. ?embed=1 일 때만 움직이고, 없으면 아무것도 하지 않는다.
   embed=1  안내·기록 재생 없이 전체 기록 그대로. 위 안내 줄·왼쪽 메뉴를 숨겨 본문이 칸을 채운다
            (안내는 tour.js, 재생·짧은 응답 지연은 static-api.js 가 같은 값을 보고 끈다)
            알림 줄은 남긴다. 기록에 없는 요청·로그처럼 정적 데모라 빠진 것을 알릴 때만 뜬다
            요청 한 건 화면은 본문(트리·오른쪽 칸)을 칸 높이에 맞춘다. 칸을 본문 위치로 내려 보여 주므로, 맞추지 않으면
            트리 줄 영역(창 높이의 64%) 아래의 모델 서버 그래프가 칸 밖으로 밀린다. 좌우로 나란한 넓은 배치에서만
   요청 한 건 화면에서 처음 그려진 뒤 한 번만:
   view=tree|chat  실행 트리 / 대화처럼 보기 · tab=causes|span|logs  오른쪽 칸 탭 · expand=all  모두 펼치기
   span=<span_id>  그 구간을 고른다(app.js 가 받는 #/trace/<id>?span= 로 옮겨 준다)
   요청 목록: q=<글>  검색 칸에 넣고 찾은 것처럼 걸러서 연다. 요청 번호 모양(16진수)이어도 그 한 건으로 옮기지 않고 목록을 거른다
   스킬 점검 화면: skill=<번호>  data/manifest.json 의 skills 순서로 미리 점검한 스킬 결과를 연다
   app.js 보다 먼저(head 에서) 읽혀야 한다. scripts/build_site_demo.py 가 index.html 에 끼워 넣는다. */
'use strict';
(() => {
  const P = new URLSearchParams(location.search);
  if (P.get('embed') !== '1') return;
  document.documentElement.classList.add('embed');
  const css = document.createElement('style');
  css.textContent = `.embed .demo-banner,.embed .nav,.embed .tour-again{display:none!important}
    .embed .app{grid-template-columns:minmax(0,1fr)}
    @media (min-width:1001px){
      .embed .body{flex:none;height:calc(100vh - 8px);grid-template-rows:minmax(0,1fr)}
      .embed .tree,.embed .side{display:flex;flex-direction:column;min-height:0}
      .embed #rows{flex:1 1 0;min-height:0;max-height:none}
      .embed .side .pane{flex:1 1 0;min-height:0;max-height:none}
    }`;
  document.head.append(css);

  // span= 는 app.js 의 첫 라우팅 전에 해시로 옮긴다
  const span = P.get('span');
  if (span && /^#\/trace\/[0-9a-f]{32}$/.test(location.hash)) history.replaceState(null, '', `${location.pathname}${location.search}${location.hash}?span=${encodeURIComponent(span)}`);

  const once = {trace: false, skill: false};
  const click = s => { const el = document.querySelector(s); if (el) el.click(); };
  function apply() {
    if (!once.trace && document.getElementById('treeFold')) {
      once.trace = true;
      const v = P.get('view'), tab = P.get('tab');
      if (v === 'tree' || v === 'chat') click(`.vtabs button[data-vw=${v}]`);
      if (/^(causes|span|logs)$/.test(tab || '')) click(`.tabs button[data-p=${tab}]`);
      if (P.get('expand') === 'all') click('#treeFold button[data-f=open]');
    }
    if (!once.skill && P.has('skill') && document.getElementById('demoSkPick')) {
      once.skill = true;
      click(`#demoSkPick button[data-demo-skill="${CSS.escape(P.get('skill'))}"]`);
    }
  }
  document.addEventListener('DOMContentLoaded', () => {
    // q= 는 목록 검색어로 넣고 목록을 다시 그린다(app.js 는 이때 이미 읽혀 첫 화면을 그리는 중이다).
    // 검색 칸 제출은 16-32자리 16진수를 요청 번호로 보고 그 한 건으로 옮기므로, app.js 의 전역(LF·route)을 빌려 검색어만 넣는다.
    // 이름이 바뀌면 검색 칸 제출로 돌아간다
    const q = P.get('q'), form = document.getElementById('searchForm');
    if (q && form && /^(#\/?(traces)?(\?.*)?)?$/.test(location.hash)) {
      document.getElementById('searchBox').value = q;
      if (typeof LF === 'object' && typeof route === 'function') { LF.q = q.trim(); route(); } else form.requestSubmit();
    }
    const view = document.getElementById('view');
    if (view) new MutationObserver(apply).observe(view, {childList: true, subtree: true});
  });
})();
