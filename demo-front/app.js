// 시연 채팅 화면. Spring(8102)의 /api/chat 으로 질문을 보내고 SSE 응답을 fetch 로 읽어 보여 준다.
// EventSource 는 헤더(traceparent, X-Fault)를 붙일 수 없어 fetch 스트림을 쓴다.
const host = window.location.hostname;
const springUrl = `http://${host}:8102`;
const jaegerUrl = `http://${host}:16686`;

const $ = (id) => document.getElementById(id);
const form = $('chat-form');
const statusEl = $('status');
const answerEl = $('answer');
const toolsEl = $('tools');
const traceEl = $('trace');
let controller = null;

async function loadAttachments() {
  try {
    const res = await fetch(`${springUrl}/api/demo-files`);
    const names = await res.json();
    for (const name of names) {
      $('attachment').append(new Option(name, name));
    }
  } catch (e) {
    setStatus('첨부 목록을 불러오지 못했다 (Spring 서버 확인)', true);
  }
}

function setStatus(text, isError = false) {
  statusEl.textContent = text;
  statusEl.classList.toggle('error', isError);
}

// SSE 한 줄(data: {...})을 화면에 반영한다. 모르는 형식은 건너뛴다.
function handleEvent(data) {
  let payload;
  try {
    payload = JSON.parse(data);
  } catch {
    return;
  }
  if (payload.success === false) {
    setStatus(`오류: ${payload.message || payload.error || '알 수 없음'}`, true);
    return;
  }
  if (payload.type === 'content_block_delta' && payload.delta?.type === 'text_delta') {
    answerEl.textContent += payload.delta.text;
  } else if (payload.type === 'content_block_start' && payload.content_block?.type === 'tool_use') {
    const li = document.createElement('li');
    li.textContent = payload.content_block.message || payload.content_block.tool_name || '도구 실행';
    toolsEl.append(li);
  }
}

async function readStream(res, chat) {
  const reader = res.body.getReader();
  const decoder = new TextDecoder();
  let buffer = '';
  let first = true;
  for (;;) {
    const { value, done } = await reader.read();
    if (done) break;
    if (first) {
      chat.firstChunk();
      setStatus('받는 중');
      first = false;
    }
    buffer += decoder.decode(value, { stream: true });
    let cut;
    while ((cut = buffer.indexOf('\n\n')) !== -1) {
      const block = buffer.slice(0, cut);
      buffer = buffer.slice(cut + 2);
      const data = block.split('\n').filter((l) => l.startsWith('data:')).map((l) => l.slice(5).trimStart()).join('\n');
      if (data) handleEvent(data);
    }
  }
}

form.addEventListener('submit', async (event) => {
  event.preventDefault();
  const question = $('question').value.trim();
  const attachment = $('attachment').value || null;
  const fault = $('fault').value;
  if (!question) return;

  answerEl.textContent = '';
  toolsEl.replaceChildren();
  setStatus('보내는 중');
  $('send').disabled = true;
  $('stop').disabled = false;
  controller = new AbortController();

  const chat = window.demoTracing.startChat({ 'app.fault': fault || 'none', 'app.attachment.count': attachment ? 1 : 0 });
  traceEl.innerHTML = `trace <a href="${jaegerUrl}/trace/${chat.traceId}" target="_blank" rel="noopener">${chat.traceId}</a>`;

  const headers = { 'Content-Type': 'application/json' };
  if (fault) headers['X-Fault'] = fault;
  let error = null;
  try {
    const res = await chat.run(() => fetch(`${springUrl}/api/chat`, {
      method: 'POST',
      headers,
      body: JSON.stringify({ question, attachment }),
      signal: controller.signal,
    }));
    if (!res.ok) {
      const text = await res.text();
      throw new Error(`HTTP ${res.status} ${text.slice(0, 200)}`);
    }
    await readStream(res, chat);
    if (!statusEl.classList.contains('error')) setStatus('완료');
  } catch (e) {
    error = e;
    setStatus(e.name === 'AbortError' ? '중단함' : `실패: ${e.message}`, e.name !== 'AbortError');
  } finally {
    chat.end(error);
    $('send').disabled = false;
    $('stop').disabled = true;
    controller = null;
  }
});

$('stop').addEventListener('click', () => controller?.abort());

loadAttachments();
