// 문서함 소스 업로드 전 검사. Spring(8102)의 /api/precheck 로 제목·본문을 보내고 AI 서버의 검사 결과를 보여 준다.
(() => {
  const springUrl = `http://${window.location.hostname}:8102`;
  const $ = (id) => document.getElementById(id);
  const statusEl = $('pc-status');
  const resultEl = $('pc-result');

  function setStatus(text, isError = false) {
    statusEl.textContent = text;
    statusEl.classList.toggle('error', isError);
  }

  // 금지어는 목록 또는 {단어: 건수}, 개인정보는 {종류: 건수} 로 온다.
  function formatWords(words) {
    if (!words) return '없음';
    const list = Array.isArray(words) ? words : Object.entries(words).map(([w, n]) => `${w} ${n}건`);
    return list.length ? list.join(', ') : '없음';
  }

  function formatPii(patterns) {
    const entries = Object.entries(patterns || {});
    return entries.length ? entries.map(([type, n]) => `${type} ${n}건`).join(', ') : '없음';
  }

  function show(words, pii, blocked) {
    resultEl.replaceChildren();
    for (const [term, value] of [['걸린 금지어', formatWords(words)], ['개인정보', formatPii(pii)], ['업로드 차단', blocked ? '차단됨' : '통과']]) {
      const dt = document.createElement('dt');
      dt.textContent = term;
      const dd = document.createElement('dd');
      dd.textContent = value;
      resultEl.append(dt, dd);
    }
  }

  $('precheck-form').addEventListener('submit', async (event) => {
    event.preventDefault();
    resultEl.replaceChildren();
    setStatus('검사 중');
    $('pc-send').disabled = true;
    try {
      const res = await fetch(`${springUrl}/api/precheck`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ title: $('pc-title').value, content: $('pc-content').value }),
      });
      const data = await res.json();
      if (data.success) {
        show(data.detected_block_words, data.detected_pii_patterns, false);
        setStatus('완료');
      } else if (data.error?.code === 'E00203') {
        // 차단이면 걸린 내용이 detail_message 에 JSON 문자열로 온다.
        const detail = JSON.parse(data.error.detail_message || '{}');
        show(detail.block_words, detail.pii_patterns, true);
        setStatus('완료');
      } else {
        throw new Error(data.error?.message || data.error || data.detail || `HTTP ${res.status}`);
      }
    } catch (e) {
      setStatus(`실패: ${e.message}`, true);
    } finally {
      $('pc-send').disabled = false;
    }
  });
})();
