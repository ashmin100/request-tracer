/* 마우스를 올리면 설명 상자를 띄운다. 화면 전체의 title 속성을 가로채 바로(0.15초) 보기 좋은 상자로 보여 준다.
   줄바꿈(\n)은 줄로, "이름: 값" 줄은 두 칸으로 맞춘다. 키보드 초점에도 같은 상자를 띄운다. */
(() => {
  const tip = document.createElement('div');
  tip.className = 'ttip';
  tip.setAttribute('role', 'tooltip');
  tip.hidden = true;
  document.addEventListener('DOMContentLoaded', () => document.body.appendChild(tip));
  let cur = null, timer = 0;
  const esc = s => String(s).replace(/[&<>"]/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;'}[c]));
  const render = text => text.split('\n').map(line => {
    const m = line.match(/^([^:：]{1,24})[:：]\s+(.+)$/);
    return m ? `<div class="tr"><span>${esc(m[1])}</span><b>${esc(m[2])}</b></div>` : `<div>${esc(line)}</div>`;
  }).join('');
  const place = (x, y) => {
    const r = tip.getBoundingClientRect(), pad = 12;
    let left = x + 14, top = y + 18;
    if (left + r.width > innerWidth - pad) left = Math.max(pad, x - r.width - 14);
    if (top + r.height > innerHeight - pad) top = Math.max(pad, y - r.height - 14);
    tip.style.left = `${left}px`; tip.style.top = `${top}px`;
  };
  const show = (el, x, y) => {
    // title 은 브라우저 기본 상자가 함께 뜨지 않게 data-tip 으로 옮겨 둔다
    if (el.hasAttribute('title')) { el.dataset.tip = el.getAttribute('title'); el.removeAttribute('title'); }
    const text = el.dataset.tip;
    if (!text) return;
    cur = el;
    tip.innerHTML = render(text);
    tip.hidden = false;
    place(x, y);
  };
  const hide = () => { clearTimeout(timer); tip.hidden = true; cur = null; };
  document.addEventListener('mouseover', e => {
    const el = e.target.closest('[title],[data-tip]');
    if (el === cur) return;
    hide();
    if (!el || el.closest('.ttip')) return;
    const {clientX: x, clientY: y} = e;
    timer = setTimeout(() => show(el, x, y), 150);
  });
  document.addEventListener('mousemove', e => { if (cur && !tip.hidden) place(e.clientX, e.clientY); });
  document.addEventListener('focusin', e => {
    const el = e.target.closest('[title],[data-tip]');
    if (!el) return;
    const b = el.getBoundingClientRect();
    show(el, b.left, b.bottom - 8);
  });
  document.addEventListener('focusout', hide);
  document.addEventListener('scroll', hide, true);
  document.addEventListener('keydown', e => { if (e.key === 'Escape') hide(); });
})();
