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

  // 입력창 아래에 고른 첨부·문서함·재현 스위치를 작은 표시로 보인다. 첨부·문서함 표시는 × 로 뺄 수 있다
  const chip = (text, cls, selectId, value) => {
    const el = document.createElement('span');
    el.className = cls ? `chip ${cls}` : 'chip';
    el.textContent = text;
    if (selectId) {
      const x = document.createElement('button');
      x.type = 'button';
      x.className = 'chip-x';
      x.textContent = '×';
      x.setAttribute('aria-label', `${text} 빼기`);
      x.addEventListener('click', () => {
        [...$(selectId).options].forEach((o) => { if (o.value === value) o.selected = false; });
        chips();
        q.focus();
      });
      el.append(x);
    }
    return el;
  };
  const chips = () => {
    const sel = (id, prefix) => [...$(id).selectedOptions].map((o) => chip(prefix + o.textContent, '', id, o.value));
    const items = [...sel('attachment', ''), ...sel('docsbot', '문서함 ')];
    if ($('opt-web').checked) items.push(chip('웹 검색'));
    if ($('fault').value) items.push(chip(`재현: ${$('fault').value}`, 'fault'));
    $('chips').replaceChildren(...items);
  };
  ['attachment', 'docsbot', 'opt-web', 'fault'].forEach((id) => $(id).addEventListener('change', chips));

  // 첨부 목록은 누를 때마다 넣고 뺀다(Ctrl 없이). 문서함은 첫 번째만 쓰므로 기본 동작 그대로 둔다
  $('attachment').addEventListener('mousedown', (e) => {
    const o = e.target.closest('option');
    if (!o) return;
    e.preventDefault();
    o.selected = !o.selected;
    $('attachment').focus();
    chips();
  });
  const clearSelection = (...ids) => {
    ids.forEach((id) => [...$(id).options].forEach((o) => { o.selected = false; }));
    chips();
  };
  // app.js 의 submit 처리기가 첨부를 읽은 뒤에 돈다. 이전 첨부는 대화 기록으로 이어진다
  $('chat-form').addEventListener('submit', () => { if (q.value.trim()) clearSelection('attachment'); });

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
    clearSelection('attachment', 'docsbot');
    q.focus();
  });

  fit();
  chips();
})();
