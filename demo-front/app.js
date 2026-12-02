// 시연 채팅 화면. Spring(8102)으로 질문을 보내고 SSE 응답을 fetch 로 읽어 보여 준다.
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
const sendButtons = ['send', 'send-docsbot', 'send-research', 'send-title'];
let controller = null;

// 「이어서 대화」면 같은 채팅방 id 와 이전 질문·답을 함께 보낸다. 「새 대화」가 비운다.
const conversation = { chatroomId: null, history: [], lastTurn: null, researchTaskId: null };

function newChatroomId() {
  return `demo-${crypto.randomUUID()}`;
}

function showRoom() {
  const { chatroomId, history, researchTaskId } = conversation;
  const parts = [chatroomId ? `채팅방 ${chatroomId} · 이전 대화 ${history.length} 건` : '새 대화'];
  if (researchTaskId) parts.push(`딥 리서치 작업 ${researchTaskId}`);
  $('room').textContent = parts.join(' · ');
}

function selected(id) {
  return [...$(id).selectedOptions].map((o) => o.value);
}

function setStatus(text, isError = false) {
  statusEl.textContent = text;
  statusEl.classList.toggle('error', isError);
}

async function loadOptions() {
  try {
    const names = await (await fetch(`${springUrl}/api/demo-files`)).json();
    for (const name of names) $('attachment').append(new Option(name, name));
    // 이 경로가 없는 예전 Spring 이면 추가 기능을 모두 끈 채로 둔다.
    const optionsRes = await fetch(`${springUrl}/api/demo-options`);
    const options = optionsRes.ok ? await optionsRes.json()
      : { docsbotIds: [], docsbotChatReady: false, deepResearchReady: false, titleReady: false };
    $('send-title').disabled = options.titleReady === false;
    for (const id of options.docsbotIds) $('docsbot').append(new Option(id, id));
    $('docsbot-box').hidden = options.docsbotIds.length === 0;
    $('send-docsbot').disabled = !(options.docsbotChatReady && options.docsbotIds.length);
    $('send-research').disabled = !options.deepResearchReady;
  } catch (e) {
    setStatus('목록을 불러오지 못했다 (Spring 서버 확인)', true);
  }
}

// SSE 한 줄(data: {...})을 화면에 반영한다. 채팅과 문서함 챗 형식을 함께 받고, 모르는 형식은 건너뛴다.
function handleEvent(data) {
  let payload;
  try {
    payload = JSON.parse(data);
  } catch {
    return;
  }
  if (payload.success === false) {
    setStatus(`오류: ${payload.message || payload.error?.message || payload.error || '알 수 없음'}`, true);
    return;
  }
  if (payload.type === 'content_block_delta' && payload.delta?.type === 'text_delta') {
    answerEl.textContent += payload.delta.text;
  } else if (payload.type === 'content_block_start' && payload.content_block?.type === 'tool_use') {
    const li = document.createElement('li');
    li.textContent = payload.content_block.message || payload.content_block.tool_name || '도구 실행';
    toolsEl.append(li);
  } else if (payload.status === 'streaming' && typeof payload.answer === 'string') {
    answerEl.textContent += payload.answer; // 문서함 챗
  }
}

async function readStream(res, run) {
  const reader = res.body.getReader();
  const decoder = new TextDecoder();
  let buffer = '';
  let first = true;
  for (;;) {
    const { value, done } = await reader.read();
    if (done) break;
    if (first) {
      run.firstChunk();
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

// 「이어서 대화」면 채팅방 id·이전 대화를 붙인다.
function continuation() {
  if (!$('opt-continue').checked) return {};
  conversation.chatroomId ||= newChatroomId();
  return { chatroomId: conversation.chatroomId, history: conversation.history };
}

function remember(question, answer) {
  conversation.lastTurn = { question, answer };
  if ($('opt-continue').checked && answer) {
    conversation.history = [...conversation.history,
      { role: 'user', content: question }, { role: 'assistant', content: answer }];
  }
  showRoom();
}

async function failIfNotOk(res) {
  if (res.ok) return;
  const text = await res.text();
  throw new Error(`HTTP ${res.status} ${text.slice(0, 300)}`);
}

function postJson(path, body, run) {
  return run.run(() => fetch(`${springUrl}${path}`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body),
    signal: controller.signal,
  }));
}

function prettyJson(text) {
  try {
    return JSON.stringify(JSON.parse(text), null, 2);
  } catch {
    return text || '';
  }
}

// 경로마다 요청을 만들고 결과를 보여 준다. 모두 같은 span(chat.submit) 아래에서 fetch 한다.
const routes = {
  async chat(run, question) {
    const fault = $('fault').value;
    const headers = { 'Content-Type': 'application/json' };
    if (fault) headers['X-Fault'] = fault;
    const body = {
      question,
      attachments: selected('attachment'),
      attachment: selected('attachment')[0] || null, // 첨부를 하나만 받던 예전 Spring 용
      docsbotIds: selected('docsbot'),
      webSearch: $('opt-web').checked,
      deepResearch: $('opt-deep').checked,
      memory: $('opt-memory').checked,
      ...continuation(),
    };
    const res = await run.run(() => fetch(`${springUrl}/api/chat`, {
      method: 'POST', headers, body: JSON.stringify(body), signal: controller.signal,
    }));
    await failIfNotOk(res);
    await readStream(res, run);
    remember(question, answerEl.textContent);
  },

  async docsbot(run, question) {
    const [docsbotId] = selected('docsbot');
    if (!docsbotId) throw new Error('문서함을 하나 고른다');
    const res = await postJson('/api/docsbot-chat', { question, docsbotId, history: continuation().history }, run);
    await failIfNotOk(res);
    await readStream(res, run);
    remember(question, answerEl.textContent);
  },

  // 되묻기가 오면 작업 id 를 기억해 두고, 질문 칸에 답을 써서 다시 누르면 같은 작업으로 이어 보낸다.
  async research(run, question) {
    conversation.chatroomId ||= newChatroomId();
    const res = await postJson('/api/deep-research', {
      question,
      chatroomId: conversation.chatroomId,
      taskId: conversation.researchTaskId,
      docsbotIds: selected('docsbot'),
      history: conversation.history,
    }, run);
    await failIfNotOk(res);
    const data = await res.json();
    run.firstChunk();
    if (!data.success) throw new Error(data.error?.message || JSON.stringify(data).slice(0, 300));
    conversation.researchTaskId = data.deepResearchTaskId;
    conversation.history = [...conversation.history, { role: 'user', content: question }];
    answerEl.textContent = data.full_message || '';
    if (data.deepResearchStatus === 'need_clarification') {
      answerEl.textContent += `\n\n되묻는 질문:\n${prettyJson(data.ask_user_input)}\n\n질문 칸에 답을 쓰고 「딥 리서치」를 다시 누른다.`;
      conversation.history = [...conversation.history, { role: 'assistant', content: data.ask_user_input || '' }];
      setStatus('되묻기');
    } else {
      setStatus('조사 중 (끝나면 결과가 여기 표시된다)');
      pollResearch(data.deepResearchTaskId);
    }
    showRoom();
  },

  async title(run) {
    const turn = conversation.lastTurn;
    if (!turn?.answer) throw new Error('먼저 채팅으로 질문 하나에 답을 받는다');
    const res = await postJson('/api/chat-title', turn, run);
    await failIfNotOk(res);
    const data = await res.json();
    run.firstChunk();
    if (!data.success) throw new Error(data.error?.message || JSON.stringify(data).slice(0, 300));
    answerEl.textContent = `제목: ${data.answer}`;
  },
};

// 딥 리서치는 AI 서버가 끝나면 Spring 으로 결과를 알린다. 화면은 그것을 5초마다 묻는다(최대 30분).
async function pollResearch(taskId) {
  for (let i = 0; i < 360; i += 1) {
    await new Promise((r) => setTimeout(r, 5000));
    if (conversation.researchTaskId !== taskId) return;
    const res = await fetch(`${springUrl}/api/deep-research/${encodeURIComponent(taskId)}/result`);
    if (!res.ok) continue;
    const data = await res.json();
    answerEl.textContent += `\n\n딥 리서치 완료: 출처 ${data.references?.length ?? 0}건`
      + (data.responseFile_id ? `, 보고서 파일 ${data.responseFile_id}` : '');
    setStatus('딥 리서치 완료');
    conversation.researchTaskId = null;
    showRoom();
    return;
  }
}

async function send(kind) {
  const question = $('question').value.trim();
  if (!question && kind !== 'title') return;

  answerEl.textContent = '';
  toolsEl.replaceChildren();
  setStatus('보내는 중');
  const wasDisabled = Object.fromEntries(sendButtons.map((id) => [id, $(id).disabled]));
  sendButtons.forEach((id) => { $(id).disabled = true; });
  $('stop').disabled = false;
  controller = new AbortController();

  const run = window.demoTracing.startChat({
    'app.demo.route': kind,
    'app.fault': (kind === 'chat' && $('fault').value) || 'none',
    'app.attachment.count': kind === 'chat' ? selected('attachment').length : 0,
  });
  traceEl.innerHTML = `trace <a href="${jaegerUrl}/trace/${run.traceId}" target="_blank" rel="noopener">${run.traceId}</a>`;

  let error = null;
  try {
    await routes[kind](run, question);
    if (['보내는 중', '받는 중'].includes(statusEl.textContent)) setStatus('완료');
  } catch (e) {
    error = e;
    setStatus(e.name === 'AbortError' ? '중단함' : `실패: ${e.message}`, e.name !== 'AbortError');
  } finally {
    run.end(error);
    sendButtons.forEach((id) => { $(id).disabled = wasDisabled[id]; });
    $('stop').disabled = true;
    controller = null;
  }
}

form.addEventListener('submit', (event) => {
  event.preventDefault();
  send('chat');
});
$('send-docsbot').addEventListener('click', () => send('docsbot'));
$('send-research').addEventListener('click', () => send('research'));
$('send-title').addEventListener('click', () => send('title'));
$('stop').addEventListener('click', () => controller?.abort());
$('reset').addEventListener('click', () => {
  Object.assign(conversation, { chatroomId: null, history: [], lastTurn: null, researchTaskId: null });
  answerEl.textContent = '';
  toolsEl.replaceChildren();
  setStatus('대기');
  showRoom();
});

loadOptions();
