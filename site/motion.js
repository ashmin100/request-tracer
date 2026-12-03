/* 정적 데모의 화면 전환 움직임. app.js 는 그대로 두고 #view 가 바뀌는 것을 지켜보다가 짧게만 움직인다.
   - 기록 재생으로 새로 들어온 목록 줄: 위에서 내려앉고 잠깐 밝게 남는다
   - 요청 한 건을 열 때: 타임라인 막대가 왼쪽에서 오른쪽으로 그려지고 요약 숫자가 0부터 올라간다
   - 진행 중 요청을 다시 그릴 때: 새 구간만 그려지고, 기존 막대는 이전 자리에서 새 자리로 옮겨 간다(시간 축이 늘어나서)
   움직임 줄이기 설정이면 아무것도 하지 않는다. scripts/build_site_demo.py 가 index.html 에 끼워 넣는다. */
'use strict';
(() => {
  const view = document.getElementById('view');
  if (!view) return;
  const still = matchMedia('(prefers-reduced-motion: reduce)');
  const EASE = 'cubic-bezier(.2,.7,.2,1)';
  const done = new WeakSet(); // 이미 본 요소. 같은 요소를 두 번 움직이지 않는다
  const shownAt = new Map(); // 목록 줄 id → 움직인 도착 시각. 5초 새로고침으로 다시 그려져도 한 번만
  let traceId = null, bars = new Map(); // 지금 열린 요청과, 구간마다 마지막으로 그린 막대 자리

  function newRows() {
    if (!window.demoReplay) return;
    view.querySelectorAll('tr.row[data-trace]').forEach(tr => {
      if (done.has(tr)) return;
      done.add(tr);
      const id = tr.dataset.trace, at = window.demoReplay.arrivedAt(id);
      if (!at || performance.now() - at > 2000 || shownAt.get(id) === at) return;
      shownAt.set(id, at);
      tr.classList.add('rp-new');
    });
  }

  function countUp(el) {
    const parts = el.textContent.split(/(\d+(?:\.\d+)?)/);
    if (parts.length < 2) return;
    const t0 = performance.now(), D = 650;
    const step = now => {
      if (!el.isConnected) return;
      const p = Math.min((now - t0) / D, 1), k = 1 - (1 - p) ** 3;
      el.textContent = parts.map((x, i) => {
        if (i % 2 === 0) return x;
        const dec = (x.split('.')[1] || '').length;
        return (+x * k).toFixed(dec);
      }).join('');
      if (p < 1) requestAnimationFrame(step);
    };
    requestAnimationFrame(step);
  }

  function traceView() {
    const tid = view.querySelector('.tsum .tid'), rows = document.getElementById('rows');
    if (!tid || !rows) return;
    const first = tid.textContent.trim() !== traceId;
    if (first) { traceId = tid.textContent.trim(); bars = new Map(); }
    let k = 0;
    rows.querySelectorAll('.r[data-s]').forEach(r => {
      if (done.has(r)) return;
      done.add(r);
      const bar = r.querySelector('.lane i');
      if (!bar) return;
      const now = {left: bar.style.left, width: bar.style.width}, old = bars.get(r.dataset.s);
      bars.set(r.dataset.s, now);
      if (!old) bar.animate([{transform: 'scaleX(0)'}, {transform: 'scaleX(1)'}], {duration: 420, delay: Math.min(k++ * 14, 360), easing: EASE, fill: 'backwards'});
      else if (old.left !== now.left || old.width !== now.width) bar.animate([old, now], {duration: 600, easing: EASE});
    });
    if (!first) return;
    view.querySelectorAll('.mini i').forEach((b, i) => b.animate([{transform: 'scaleX(0)'}, {transform: 'scaleX(1)'}], {duration: 420, delay: Math.min(i * 6, 300), easing: EASE, fill: 'backwards'}));
    // 시작 시각·요청 id 는 세지 않는다
    view.querySelectorAll('.tsum .kv').forEach(kv => { const b = kv.querySelector('b'); if (b && !/^시작/.test(kv.textContent.trim())) countUp(b); });
  }

  new MutationObserver(recs => {
    if (still.matches || recs.every(r => r.target.closest && r.target.closest('.tsum'))) return; // 숫자 세기가 바꾼 글자는 무시
    newRows();
    traceView();
  }).observe(view, {childList: true, subtree: true});
  window.addEventListener('hashchange', () => { traceId = null; }); // 다른 화면에 갔다 오면 다시 그린다
})();
