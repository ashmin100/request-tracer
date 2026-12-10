// 시연 화면의 겉동작(입력창, + 메뉴, 시연 도구 패널, 대화 표시). 요청을 보내는 일은 app.js 가 한다.
// app.js 가 submit·click 처리 첫 줄에서 질문을 읽은 뒤에 이 파일의 처리기가 돈다(등록 순서).
(() => {
  const $ = (id) => document.getElementById(id);
  const q = $('question');
  const composer = document.querySelector('.composer');

  const fit = () => {
    q.style.height = 'auto';
    q.style.height = `${q.scrollHeight}px`;
    composer.classList.toggle('empty', !q.value.trim());
  };
  q.addEventListener('input', fit);
  // 한글 조합 중 Enter 는 글자 확정이라 보내지 않는다
  q.addEventListener('keydown', (e) => {
    if (e.key === 'Enter' && !e.shiftKey && !e.isComposing) {
      e.preventDefault();
      $('chat-form').requestSubmit();
    }
  });

  const toggle = (btn, box, open = box.hidden) => {
    box.hidden = !open;
    btn.setAttribute('aria-expanded', String(open));
  };
  $('plus').addEventListener('click', () => toggle($('plus'), $('plus-menu')));
  document.addEventListener('click', (e) => {
    if (!e.target.closest('.plus-wrap')) toggle($('plus'), $('plus-menu'), false);
  });
  $('tools-toggle').addEventListener('click', () => toggle($('tools-toggle'), $('demo-panel')));
  $('demo-close').addEventListener('click', () => toggle($('tools-toggle'), $('demo-panel'), false));

  // 입력창 아래에 고른 첨부·문서함·재현 스위치를 작은 표시로 보인다
  const chips = () => {
    const sel = (id) => [...$(id).selectedOptions].map((o) => o.textContent);
    const items = [...sel('attachment'), ...sel('docsbot').map((d) => `문서함 ${d}`)]
      .map((t) => `<span class="chip">${t.replace(/</g, '&lt;')}</span>`);
    if ($('opt-web').checked) items.push('<span class="chip">웹 검색</span>');
    if ($('fault').value) items.push(`<span class="chip fault">재현: ${$('fault').value}</span>`);
    $('chips').innerHTML = items.join('');
  };
  ['attachment', 'docsbot', 'opt-web', 'fault'].forEach((id) => $(id).addEventListener('change', chips));

  const recent = $('recent');
  const show = () => {
    const text = q.value.trim();
    if (!text) return;
    $('q-echo').textContent = text;
    $('thread').hidden = false;
    document.body.classList.add('has-chat');
    recent.querySelector('.on')?.classList.remove('on');
    const li = document.createElement('li');
    li.textContent = text;
    li.className = 'on';
    recent.prepend(li);
    $('recent-empty').hidden = true;
    q.value = '';
    fit();
  };
  $('chat-form').addEventListener('submit', show);
  $('send-docsbot').addEventListener('click', show);
  $('send-research').addEventListener('click', show);

  $('reset').addEventListener('click', () => {
    $('thread').hidden = true;
    document.body.classList.remove('has-chat');
    recent.querySelector('.on')?.classList.remove('on');
    q.focus();
  });

  fit();
  chips();
})();
