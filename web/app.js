/* 요청 추적기 화면. 의존성 없음.
   데이터: 같은 출처의 분석 API(/api/*). 주소에 ?fixtures=1 이면 web/fixtures/*.json 을 읽는다.
   고정 데이터 모드에서 &state=empty|down|offline|error 로 상태 화면을 확인할 수 있다.
   span 이름·오류 메시지 등 데이터는 모두 esc() 를 거쳐 넣는다. */
'use strict';

const QS = new URLSearchParams(location.search);
const FIX = QS.get('fixtures') === '1';
const FIX_STATE = FIX ? QS.get('state') : null;
if (QS.get('theme') === 'dark' || QS.get('theme') === 'light') document.documentElement.dataset.theme = QS.get('theme');

const $ = id => document.getElementById(id);
const ESC = {'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'};
const esc = v => String(v ?? '').replace(/[&<>"']/g, c => ESC[c]);
const sleep = ms => new Promise(r => setTimeout(r, ms));

/* ---------- 표기 ---------- */
const RULES = {
  R1: '생성 속도 저하', R2: '저장 대기', R3: '모델 서버 대기열', R4: '큰 파일 파싱', R5: '답 붙잡기',
  R6: '답 되돌림', R7: '첫 토큰 없음', R8: '도구 오류 반복', R9: '모델 입력 한도 초과', R10: '에이전트 준비 지연',
  C1: '느린 DB 쿼리', C2: '외부 호출 대기', C3: '평소보다 느림', C4: '오류 연쇄', R11: '도구가 오류를 결과로 넘김',
};
const SERVICE_LABEL = {'demo-front': '브라우저', 'demo-spring': '웹 서버'};
const svcLabel = s => SERVICE_LABEL[s] || s;
// [표시 이름, 막대 색, 글자 칩 배경]
const KC = {
  http: ['HTTP', 'var(--slate)', '#56606e'], llm: ['LLM', 'var(--blue)', '#1f5ae0'], tool: ['Tool', 'var(--green)', '#0a7343'],
  es: ['ES', 'var(--amber)', '#875c00'], db: ['DB', 'var(--amber)', '#875c00'], parse: ['Parse', 'var(--violet)', '#6438e8'],
  hold: ['Hold', 'var(--red)', '#c0221c'], agent: ['Agent', 'var(--slate)', '#56606e'], image: ['Image', 'var(--teal)', '#0b7285'],
  precheck: ['Precheck', 'var(--slate)', '#4a5568'],
};
function category(s) {
  const n = s.name || '', a = s.attrs || {};
  if (n.startsWith('chat ')) return 'llm'; // LLM 은 "chat {모델}" 형태만. chat.submit 같은 브라우저 구간은 아님
  if (n.startsWith('image.')) return 'image';
  if (n === 'content.precheck') return 'precheck';
  if (n.startsWith('execute_tool')) return 'tool';
  if (n.startsWith('subagent') || n.startsWith('agent.')) return 'agent';
  if (n.startsWith('parse')) return 'parse';
  if (n.startsWith('es.')) return 'es';
  if (n === 'stream.hold') return 'hold';
  if (a['db.system']) return 'db';
  return 'http';
}
const LAYER = {main: '메인', in_tool: '도구 안'};
const SEG_LABEL = [
  [/^agent\.prepare/, '준비'], [/^parse/, '파싱'], [/^chat in_tool/, '도구 안 LLM'], [/^chat main/, '메인 LLM'], [/^chat/, 'LLM'],
  [/^es\.write/, 'ES 저장'], [/^es\.search/, 'ES 검색'], [/^stream\.hold/, '답 붙잡기'], [/^file\.download/, '파일 받기'], [/^execute_tool/, '도구'],
];
const segLabel = k => (SEG_LABEL.find(([re]) => re.test(k)) || [0, k])[1];
const PII = {api_key: 'API 키 모양', email: '이메일', phone: '전화번호', mobile_phone: '휴대전화 번호', rrn: '주민등록번호 모양', card: '카드번호 모양'};
const EGRESS_KIND = {llm: '외부 AI 모델', search: '웹 검색', url: '웹 페이지 읽기', internal_llm: '회사 안 AI 모델'};
const SEV = {high: 0, mid: 1, low: 2};

function fmtMs(ms) {
  if (ms == null || isNaN(ms)) return '—';
  if (ms < 0) return `-${fmtMs(-ms)}`;  // 서버 간 시계 차이로 생긴 음수도 양수와 같은 표기로
  if (ms < 1) return ms > 0 ? '<1ms' : '0ms';
  if (ms < 1000) return `${Math.round(ms)}ms`;
  if (ms < 60000) return `${(ms / 1000).toFixed(1)}s`;
  const m = Math.floor(ms / 60000), s = Math.round((ms % 60000) / 1000);
  return s ? `${m}m ${s}s` : `${m}m`;
}
function fmtK(n) {
  if (n == null || isNaN(n)) return '—';
  if (n >= 1e6) return `${(n / 1e6).toFixed(2)}M`;
  if (n >= 1000) return `${(n / 1000).toFixed(1)}k`;
  return String(Math.round(n));
}
const fmtInt = n => (n == null ? '—' : Number(n).toLocaleString('ko-KR', {maximumFractionDigits: 0}));
const fmtPct = r => (r == null || isNaN(r) ? '—' : `${(r * 100).toFixed(1)}%`);
const pad2 = n => String(n).padStart(2, '0');
function fmtTime(us, withDate) {
  if (!us) return '—';
  const d = new Date(us / 1000);
  const t = `${pad2(d.getHours())}:${pad2(d.getMinutes())}:${pad2(d.getSeconds())}`;
  const today = new Date().toDateString() === d.toDateString();
  return withDate || !today ? `${pad2(d.getMonth() + 1)}-${pad2(d.getDate())} ${t}` : t;
}
function quantile(arr, q) {
  if (!arr.length) return null;
  const s = [...arr].sort((a, b) => a - b), i = (s.length - 1) * q, lo = Math.floor(i), hi = Math.ceil(i);
  return s[lo] + (s[hi] - s[lo]) * (i - lo);
}
const asList = (d, ...keys) => (Array.isArray(d) ? d : keys.map(k => d && d[k]).find(Array.isArray) || []);

/* ---------- 평소 기준 ---------- */
// 보는 사람별 선택. 우선순위: 주소 쿼리 > localStorage > 기본값(최근 7일, 같은 구간만). 모든 API 호출에 붙인다.
const BL_WINDOWS = [[1, '1시간'], [3, '3시간'], [6, '6시간'], [12, '12시간'], [24, '24시간'], [168, '7일'], [720, '30일']];
const BL_GROUPS = [['route', '같은 요청 경로'], ['model', '같은 모델'], ['file_ext', '같은 첨부 형식']];
const BL_MAX = [300, 1000, 3000];
const BL_MIN_SAMPLES = 5; // analyzer rules/config.yaml baseline.min_samples 와 같은 값
const BL = {window: 168, from_us: null, to_us: null, groups: [], max: 300}; // window: 시간 수 또는 'custom'
const parseGroups = v => (Array.isArray(v) ? v : String(v || '').split(',')).map(s => String(s).trim()).filter(g => BL_GROUPS.some(([k]) => k === g));
(() => {
  let saved = {};
  try { saved = JSON.parse(localStorage.getItem('reqtrace.baseline') || '{}') || {}; } catch (e) { /* 저장소 없음 */ }
  const fromQ = ['baseline_window', 'baseline_from_us', 'baseline_group', 'baseline_max_traces'].some(k => QS.has(k));
  const src = fromQ ? {window: QS.get('baseline_window'), from_us: QS.get('baseline_from_us'), to_us: QS.get('baseline_to_us'), groups: QS.get('baseline_group'), max: QS.get('baseline_max_traces')} : saved;
  const f = +src.from_us, t = +src.to_us;
  if (f > 0 && t > f && (src.window === 'custom' || !src.window)) Object.assign(BL, {window: 'custom', from_us: f, to_us: t});
  else if (BL_WINDOWS.some(([v]) => v === +src.window)) BL.window = +src.window;
  BL.groups = parseGroups(src.groups);
  if (BL_MAX.includes(+src.max)) BL.max = +src.max;
})();
const blReady = () => BL.window !== 'custom' || (BL.from_us > 0 && BL.to_us > BL.from_us);
function blParams() {
  const p = {};
  if (BL.window === 'custom') { p.baseline_from_us = String(BL.from_us); p.baseline_to_us = String(BL.to_us); }
  else p.baseline_window = String(BL.window);
  if (BL.groups.length) p.baseline_group = BL.groups.join(',');
  p.baseline_max_traces = String(BL.max);
  return p;
}
function saveBaseline() {
  try { localStorage.setItem('reqtrace.baseline', JSON.stringify(BL)); } catch (e) { /* 저장소 없음 */ }
  const u = new URL(location.href);
  ['baseline_window', 'baseline_from_us', 'baseline_to_us', 'baseline_group', 'baseline_max_traces', 'baseline_scope'].forEach(k => u.searchParams.delete(k));
  Object.entries(blParams()).forEach(([k, v]) => u.searchParams.set(k, v));
  history.replaceState(null, '', u.pathname + u.search + u.hash);
}
function withBaseline(path) {
  if (!blReady() || path.startsWith('/api/skills') || path.startsWith('/api/deps')) return path; // 스킬 점검·패키지 의존성은 추적 데이터와 별개
  const [p, q] = path.split('?');
  const sp = new URLSearchParams(q || '');
  Object.entries(blParams()).forEach(([k, v]) => sp.set(k, v));
  return `${p}?${sp}`;
}
const fmtShort = us => { const d = new Date(us / 1000); return `${pad2(d.getMonth() + 1)}-${pad2(d.getDate())} ${pad2(d.getHours())}:${pad2(d.getMinutes())}`; };
const windowLabel = h => { const w = BL_WINDOWS.find(([v]) => v === +h); return `최근 ${w ? w[1] : `${h}시간`}`; };
const groupLabel = gs => ['같은 구간', ...BL_GROUPS.filter(([k]) => gs.includes(k)).map(([, l]) => l)].slice(gs.length ? 1 : 0).join('+');
// cause.evidence 의 평소 기준 한 줄
const BL_KEYS = ['baseline_window_hours', 'baseline_from_us', 'baseline_to_us', 'baseline_group', 'baseline_group_requested', 'baseline_group_used', 'baseline_samples', 'baseline_source'];
function baselineText(ev) {
  if (!ev) return '';
  // 표본이 BL_MIN_SAMPLES(분석기 설정 min_samples) 보다 적어 설정 기본값을 쓴 경우
  if (ev.baseline_source === 'default') return `평소: 기본값 사용${ev.baseline_samples != null ? ` · 표본 ${fmtInt(ev.baseline_samples)}건(${BL_MIN_SAMPLES}건 미만)` : ''}`;
  if (ev.baseline_source === 'none') return '평소: 표본 없음';
  if (!BL_KEYS.some(k => ev[k] != null)) return '';
  const parts = [];
  if (ev.baseline_window_hours != null) parts.push(windowLabel(ev.baseline_window_hours));
  else if (ev.baseline_from_us && ev.baseline_to_us) {
    // 분석 API 는 기간을 from/to 로 준다. 길이가 고를 수 있는 기간과 같으면 "최근 N" 으로 보인다
    const h = (ev.baseline_to_us - ev.baseline_from_us) / 3.6e9;
    const w = BL_WINDOWS.find(([v]) => Math.abs(v - h) < 0.01);
    parts.push(w ? windowLabel(w[0]) : `${fmtShort(ev.baseline_from_us)} ~ ${fmtShort(ev.baseline_to_us)}`);
  }
  const used = parseGroups(ev.baseline_group_used ?? ev.baseline_group);
  const req = ev.baseline_group_requested != null ? parseGroups(ev.baseline_group_requested) : used;
  const same = req.length === used.length && req.every(g => used.includes(g));
  parts.push(same ? groupLabel(used) : `표본 부족으로 ${groupLabel(used)} 기준`);
  if (ev.baseline_samples != null) parts.push(`표본 ${fmtInt(ev.baseline_samples)}건`);
  return `평소: ${parts.join(' · ')}`;
}
// 상세·현황 응답의 baseline: 실제 기록이 요청 기간보다 짧으면 설정 칸 옆에 표시
function showActual(b) {
  const el = $('blActual');
  if (!el) return;
  const short = b && b.actual_earliest_us && b.requested_from_us && b.actual_earliest_us > b.requested_from_us;
  const capped = b && b.max_traces != null && b.traces_scanned != null && b.traces_scanned >= b.max_traces;
  const parts = [];
  if (capped) parts.push(`최근 추적 ${fmtInt(b.max_traces)}개까지만 사용(기간 일부)`);
  if (short) parts.push(`실제 기록: ${fmtShort(b.actual_earliest_us)} 부터${capped || b.traces_scanned == null ? '' : ` · 추적 ${fmtInt(b.traces_scanned)}개`}`);
  el.textContent = parts.join(' · ');
}

/* ---------- API ---------- */
class ApiError extends Error {
  constructor(kind, msg) { super(msg); this.kind = kind; } // kind: offline | store | notfound | http
}
async function api(path, body, signal) {
  path = withBaseline(path);
  if (FIX) return fixture(path, body);
  let res;
  try {
    res = await fetch(path, body
      ? {method: 'POST', headers: {'Content-Type': 'application/json', Accept: 'application/json'}, body: JSON.stringify(body), signal}
      : {headers: {Accept: 'application/json'}, signal});
  } catch (e) {
    throw new ApiError('offline', '분석 서버에 연결할 수 없습니다');
  }
  if (res.status === 404) throw new ApiError('notfound', 'HTTP 404');
  if (res.status === 502 || res.status === 503 || res.status === 504) throw new ApiError('store', `HTTP ${res.status}`);
  if (!res.ok) throw new ApiError('http', `HTTP ${res.status} · ${path.split('?')[0]}`);
  try { return await res.json(); } catch (e) { throw new ApiError('http', '응답이 JSON 이 아닙니다'); }
}
// 분석 API 는 Jaeger 가 꺼져도 빈 결과를 준다. 빈 결과일 때만 /healthz 로 저장소 상태를 본다.
async function storeDown() {
  if (FIX) return FIX_STATE === 'down';
  try {
    const r = await fetch('/healthz', {headers: {Accept: 'application/json'}});
    if (!r.ok) return true;
    const j = await r.json().catch(() => ({}));
    for (const k of ['jaeger', 'store', 'trace_store']) {
      if (j && k in j) {
        const v = j[k];
        return v === false || (typeof v === 'string' && !/^(ok|up|true)$/i.test(v)) || (v && typeof v === 'object' && v.ok === false);
      }
    }
    return false;
  } catch (e) { return false; }
}

const FIX_FILES = [
  [/^\/api\/traces\/([0-9a-zA-Z]+)$/, m => `trace-${m[1]}.json`],
  [/^\/api\/traces\/([0-9a-zA-Z]+)\/logs$/, m => `logs-${m[1]}.json`],
  [/^\/api\/logs\/sources$/, () => 'logs-sources.json'],
  [/^\/api\/traces$/, () => 'traces.json'],
  [/^\/api\/errors$/, () => 'errors.json'],
  [/^\/api\/security\/egress$/, () => 'security.json'],
  [/^\/api\/security\/precheck$/, () => 'security-precheck.json'],
  [/^\/api\/security\/report$/, () => 'security-report.json'],
  [/^\/api\/service-map$/, () => 'service-map.json'],
  [/^\/api\/compare$/, () => 'compare.json'],
  [/^\/api\/stats\/spans$/, () => 'stats-spans.json'],
  [/^\/api\/stats\/spans\/distribution$/, () => 'span-distribution.json'],
  [/^\/api\/metrics\/llm$/, () => 'metrics-llm.json'],
  [/^\/api\/overview$/, () => 'overview.json'],
  [/^\/api\/threads$/, () => 'threads.json'],
  [/^\/api\/skills\/check$/, () => 'skills-check.json'],
  [/^\/api\/skills\/recommend$/, () => 'skills-recommend.json'],
  [/^\/api\/threads\/([^/]+)$/, m => `thread-${decodeURIComponent(m[1])}.json`],
];
const FIX_EMPTY = {
  'security.json': {external_calls: 0, internal_only_ratio: 0, redacted: {}, content_enabled: false, egress: []},
  'security-report.json': {requests: [], services: []},
  'service-map.json': {nodes: [], edges: []}, 'overview.json': {}, 'logs-sources.json': {enabled: false, services: []}, 'skills-recommend.json': {categories: [], items: [], sources: []}, 'security-precheck.json': {checks: 0, blocked: 0, with_hits: 0, block_words: [], pii: [], by_source: []},
};
async function fixture(path, body) {
  await sleep(120);
  const [p, q] = path.split('?');
  const hit = FIX_FILES.map(([re, f]) => [re.exec(p), f]).find(([m]) => m);
  if (!hit) throw new ApiError('notfound', 'HTTP 404');
  const file = hit[1](hit[0]);
  if (FIX_STATE === 'offline') throw new ApiError('offline', '분석 서버에 연결할 수 없습니다');
  if (FIX_STATE === 'error') throw new ApiError('http', 'HTTP 500 · 고정 데이터 상태 시험');
  if (FIX_STATE === 'empty' || FIX_STATE === 'down') {
    if (file.startsWith('trace-')) throw new ApiError('notfound', 'HTTP 404');
    return file in FIX_EMPTY ? FIX_EMPTY[file] : [];
  }
  const res = await fetch(`fixtures/${file}`);
  if (!res.ok && file.startsWith('logs-')) return {enabled: true, request_ids: [], lines: [], truncated: false, searched_files: []};
  if (!res.ok) throw new ApiError('notfound', 'HTTP 404');
  let data = await res.json();
  if (file.startsWith('logs-') && data.lines) {
    // 고정 데이터: files·archive 파라미터를 흉내 낸다(지난 날짜 파일은 archive/ 아래)
    const f = new URLSearchParams(q || '');
    const want = (f.get('files') || '').split(',');
    const arch = f.get('archive') === '1';
    const keep = file => want.includes(file.split('/').pop()) && (arch || !file.startsWith('archive/'));
    data = {...data, lines: data.lines.filter(l => keep(l.file)), searched_files: asList(data.searched_files).filter(keep)};
  }
  if (file === 'traces.json') {
    const f = new URLSearchParams(q || '');
    const needle = (f.get('q') || '').toLowerCase();
    data = data.filter(t => (!f.get('service') || t.service === f.get('service'))
      && (!f.get('min_ms') || t.total_ms >= +f.get('min_ms'))
      && (f.get('error') !== 'true' || t.error)
      && (!needle || [t.trace_id, t.root_name, t.service].some(v => String(v).toLowerCase().includes(needle))));
    // 고정 데이터의 시각은 과거라 from/to 는 적용하지 않는다
    if (f.get('sort') === 'tokens') data = [...data].sort((a, b) => (b.tokens_in + b.tokens_out) - (a.tokens_in + a.tokens_out));
  }
  if (file === 'skills-recommend.json') {
    const f = new URLSearchParams(q || ''), cat = f.get('category'), needle = (f.get('q') || '').toLowerCase();
    data = {...data, items: data.items.filter(x => (!cat || asList(x.categories).includes(cat)) && (!needle || [x.name, x.summary_ko, x.publisher].some(v => String(v || '').toLowerCase().includes(needle))))};
  }
  if (file === 'span-distribution.json') {
    // 구간 이름별 응답. 파일에 없는 이름은 API 가 아직 없는 경우(404)로 흉내 낸다
    const name = new URLSearchParams(q || '').get('name');
    if (!Object.prototype.hasOwnProperty.call(data, name)) throw new ApiError('notfound', 'HTTP 404');
    data = data[name];
  }
  if (file === 'compare.json' && body && body.trace_ids) {
    const pick = data.filter(r => body.trace_ids.includes(r.trace_id));
    if (pick.length) data = pick;
  }
  return data;
}

/* ---------- 상태 화면 ---------- */
function stateHtml(kind, detail) {
  const S = {
    empty: ['', '아직 수집된 요청이 없습니다', '브라우저나 웹 서버에서 요청을 보내면 몇 초 안에 여기에 나타납니다.'],
    store: ['wait', 'Collector·Jaeger 에 연결할 수 없습니다', '추적 저장소가 꺼져 있거나 아직 수집 중입니다. 저장소를 띄운 뒤 다시 시도하세요.'],
    offline: ['err', '분석 서버에 연결할 수 없습니다', '분석 API(같은 주소의 /api)가 응답하지 않습니다. 고정 데이터로 보려면 주소에 ?fixtures=1 을 붙이세요.'],
    notfound: ['', '이 요청을 찾을 수 없습니다', 'trace 가 아직 저장되지 않았거나 보관 기간이 지났습니다. 몇 초 뒤 다시 시도하세요.'],
    http: ['err', 'API 오류', ''],
  };
  const [cls, title, msg] = S[kind] || S.http;
  return `<div class="state ${cls}" role="status"><b>${esc(title)}</b><p>${esc(detail || msg)}</p><button class="btn" data-act="retry">다시 시도</button></div>`;
}
// 불러오는 동안 내용이 들어올 자리를 연한 회색 판으로 미리 그리고, 그 위로 밝은 띠가 지나가게 한다(스켈레톤 로딩)
const SKEL_W = [92, 78, 85, 64, 88, 71];
const loadingHtml = (t = '불러오는 중') => `<div class="loading skel" role="status" aria-live="polite"><span class="cap">${esc(t)}</span>
  <div class="srow"><i class="blk"></i><i class="blk"></i><i class="blk"></i></div>
  ${SKEL_W.map(w => `<i style="width:${w}%"></i>`).join('')}</div>`;
function errorHtml(e) {
  if (e instanceof ApiError) return stateHtml(e.kind, e.kind === 'http' ? e.message : '');
  console.error(e);
  return stateHtml('http', String(e && e.message || e));
}
async function emptyHtml(msg) {
  return (await storeDown()) ? stateHtml('store') : stateHtml('empty', msg);
}

/* ---------- 라우터 ---------- */
const view = $('view');
let gen = 0;
let timers = [];
const cache = {list: null, lastTrace: null};
const crumb = (...parts) => {
  $('crumb').innerHTML = parts.map((p, i) => (i === parts.length - 1 ? `<b>${esc(p[0])}</b>` : `<a href="${esc(p[1])}">${esc(p[0])}</a> ›`)).join(' ');
};
function parseHash() {
  const h = location.hash.replace(/^#\/?/, '');
  const [path, qs] = h.split('?');
  const parts = path.split('/');
  return {name: parts[0] || 'traces', arg: parts[1] ? decodeURIComponent(parts[1]) : null, q: new URLSearchParams(qs || '')};
}
const ROUTES = {};
function route() {
  timers.forEach(clearInterval); timers = [];
  observers.forEach(o => o.disconnect()); observers = [];
  const r = parseHash();
  if (!ROUTES[r.name]) r.name = 'traces';
  document.querySelectorAll('.nav a.tab').forEach(a => {
    const on = a.dataset.v === (r.name === 'thread' ? 'threads' : r.name);
    if (on) a.setAttribute('aria-current', 'page'); else a.removeAttribute('aria-current');
  });
  const token = ++gen;
  showActual(null);
  document.querySelector('.bbar').hidden = r.name === 'skills' || r.name === 'security' || r.name === 'deps'; // 평소 값을 쓰지 않는 화면
  window.scrollTo(0, 0);
  ROUTES[r.name](r, token).catch(e => { if (token === gen) view.innerHTML = errorHtml(e); });
}
window.addEventListener('hashchange', route);
view.addEventListener('click', e => { if (e.target.closest('[data-act=retry]')) route(); });
let observers = [];
function onResize(el, fn) { const o = new ResizeObserver(fn); o.observe(el); observers.push(o); }

$('searchForm').addEventListener('submit', e => {
  e.preventDefault();
  const v = $('searchBox').value.trim();
  if (/^[0-9a-f]{16,32}$/i.test(v)) { location.hash = `#/trace/${v.toLowerCase()}`; return; }
  LF.q = v;
  if (parseHash().name === 'traces') route(); else location.hash = '#/traces';
});

/* ---------- 요청 목록 ---------- */
const RANGES = [['15m', '15분', 15 * 60], ['1h', '1시간', 3600], ['24h', '24시간', 86400], ['all', '전체', 0]];
const MINS = [[0, '모든 응답 시간'], [1000, '1초 이상'], [5000, '5초 이상'], [30000, '30초 이상']];
const LIMITS = [100, 300, 500]; // 분석 API 의 limit 상한이 500
const LF = {sort: 'time', limit: 100, service: '', range: '24h', min: 0, error: false, causes: false, precheck: false, bg: false, q: '', bin: null, auto: true};
const picked = new Set();

ROUTES.traces = async (r, token) => {
  crumb(['요청 목록']);
  view.innerHTML = `<div class="pad"><div class="chips" id="lfil"></div><div id="lbody">${loadingHtml()}</div></div>
    <div class="bar" id="cbar" hidden></div>`;
  renderFilters();
  renderCbar();
  await loadList(token, true);
  timers.push(setInterval(() => { if (LF.auto && !document.hidden && token === gen) loadList(token, false); }, 5000));
};

function renderFilters() {
  const svcs = [...new Set((cache.list || []).map(t => t.service).concat(LF.service ? [LF.service] : []))].sort();
  const pressed = b => `aria-pressed="${b}"`;
  $('lfil').innerHTML = `
    <select id="fSort" aria-label="정렬"><option value="time"${LF.sort === 'time' ? ' selected' : ''}>최근 순</option><option value="tokens"${LF.sort === 'tokens' ? ' selected' : ''}>토큰 많은 순</option></select>
    <select id="fLimit" aria-label="최대 건수">${LIMITS.map(n => `<option value="${n}"${LF.limit === n ? ' selected' : ''}>최대 ${n}건</option>`).join('')}</select>
    <select id="fSvc" aria-label="서비스"><option value="">모든 서비스</option>${svcs.map(s => `<option value="${esc(s)}"${s === LF.service ? ' selected' : ''}>${esc(svcLabel(s))}</option>`).join('')}</select>
    ${RANGES.map(([k, l]) => `<button data-range="${k}" ${pressed(LF.range === k)}>${l === '전체' ? '전체 기간' : `최근 ${esc(l)}`}</button>`).join('')}
    ${MINS.map(([v, l]) => `<button data-min="${v}" ${pressed(LF.min === v)}>${esc(l)}</button>`).join('')}
    <button data-tog="error" ${pressed(LF.error)}>오류만</button>
    <button data-tog="causes" ${pressed(LF.causes)}>원인 있음</button>
    <button data-tog="precheck" ${pressed(LF.precheck)}>검사에 걸림</button>
    <button data-tog="bg" ${pressed(LF.bg)} title="응답을 보낸 뒤에도 학습·색인·저장 같은 작업이 이어진 요청">응답 뒤 작업 있음</button>
    ${LF.q ? `<button data-clear="q" aria-pressed="true">검색: ${esc(LF.q)} ✕</button>` : ''}
    ${LF.bin ? `<button data-clear="bin" aria-pressed="true">${esc(fmtMs(LF.bin[0]))}–${LF.bin[1] === Infinity ? '' : esc(fmtMs(LF.bin[1]))} ✕</button>` : ''}
    <span class="sp"></span>
    <button data-tog="auto" ${pressed(LF.auto)} title="5초마다 목록을 다시 불러온다">5초 새로고침</button>`;
}
document.addEventListener('change', e => {
  if (e.target.id === 'fSvc') { LF.service = e.target.value; LF.bin = null; reloadList(); }
  if (e.target.id === 'fSort') { LF.sort = e.target.value; reloadList(); }
  if (e.target.id === 'fLimit') { LF.limit = +e.target.value; reloadList(); }
  if (e.target.matches('input[data-pick]')) {
    const id = e.target.dataset.pick;
    if (e.target.checked) picked.add(id); else picked.delete(id);
    renderCbar();
  }
});
document.addEventListener('click', e => {
  const b = e.target.closest('#lfil button');
  if (!b) return;
  if (b.dataset.range) LF.range = b.dataset.range;
  else if (b.dataset.min) LF.min = +b.dataset.min;
  else if (b.dataset.tog) LF[b.dataset.tog] = !LF[b.dataset.tog];
  else if (b.dataset.clear) LF[b.dataset.clear] = b.dataset.clear === 'q' ? '' : null;
  if (b.dataset.tog === 'auto' || b.dataset.tog === 'causes' || b.dataset.tog === 'precheck' || b.dataset.tog === 'bg' || b.dataset.clear === 'bin') { renderFilters(); renderList(); return; }
  LF.bin = null;
  reloadList();
});
function reloadList() { renderFilters(); loadList(gen, true); }

let listSeq = 0; // 마지막으로 보낸 목록 요청. 먼저 보낸 요청이 늦게 와서 바뀐 필터의 결과를 덮지 않게 한다
async function loadList(token, showLoading) {
  const seq = ++listSeq;
  const p = new URLSearchParams();
  if (LF.service) p.set('service', LF.service);
  const span = RANGES.find(x => x[0] === LF.range)[2];
  if (span) { const now = Date.now() * 1000; p.set('from', String(now - span * 1e6)); p.set('to', String(now)); }
  else p.set('from', '1'); // 전체 기간. from 이 없거나 0 이면 분석 API 가 최근 1시간으로 본다
  if (LF.min) p.set('min_ms', String(LF.min));
  if (LF.error) p.set('error', 'true');
  if (LF.q) p.set('q', LF.q);
  if (LF.sort === 'tokens') p.set('sort', 'tokens');
  p.set('limit', String(LF.limit));
  if (showLoading) $('lbody').innerHTML = loadingHtml();
  try {
    const d = await api(`/api/traces?${p}`);
    if (token !== gen || seq !== listSeq) return;
    cache.list = asList(d, 'traces', 'items');
    $('navCount').textContent = cache.list.length ? fmtInt(cache.list.length) : '';
    renderFilters();
    await renderList();
  } catch (e) {
    if (token !== gen || seq !== listSeq) return;
    if (showLoading || !cache.list) $('lbody').innerHTML = errorHtml(e);
    else { const n = $('lstale'); if (n) n.textContent = `새로고침 실패 · ${e.message}`; }
  }
}

function histBins(rows) {
  const vals = rows.map(t => t.total_ms);
  const q95 = quantile(vals, 0.95) || 1000;
  const NICE = [1, 2, 5, 10, 15, 30, 60, 120, 300, 600, 1800].map(s => s * 1000);
  const hi = NICE.find(v => v >= q95 * 1.05) || NICE[NICE.length - 1];
  const n = 24, w = hi / n;
  const bins = Array.from({length: n + 1}, (_, i) => ({lo: i * w, hi: i === n ? Infinity : (i + 1) * w, all: 0, cz: 0}));
  rows.forEach(t => { const b = bins[Math.min(Math.floor(t.total_ms / w), n)]; b.all++; if ((t.causes || []).length) b.cz++; });
  return {bins, hi};
}

async function renderList() {
  const el = $('lbody');
  if (!el) return;
  const data = cache.list || [];
  if (!data.length) { el.innerHTML = await emptyHtml(); return; }
  const {bins, hi} = histBins(data);
  const mx = Math.max(...bins.map(b => b.all), 1);
  const rows = data.filter(t => (!LF.causes || (t.causes || []).length) && (!LF.precheck || t.precheck_blocked || t.precheck_hits > 0) && (!LF.bg || t.background_ms != null) && (!LF.bin || (t.total_ms >= LF.bin[0] && t.total_ms < LF.bin[1])));
  const hist = bins.map((b, i) => {
    const on = LF.bin && LF.bin[0] === b.lo;
    const label = `${fmtMs(b.lo)}${b.hi === Infinity ? ' 이상' : `–${fmtMs(b.hi)}`} · ${b.all}건${b.cz ? ` (원인 ${b.cz})` : ''}`;
    const h = (b.all / mx) * 100, czh = b.all ? (b.cz / b.all) * h : 0;
    return `<button data-bin="${i}" class="${b.cz && b.cz * 2 >= b.all ? 'sl' : ''}${LF.bin && !on ? ' dim' : ''}" title="${esc(label)}" aria-label="${esc(label)}" aria-pressed="${!!on}" style="flex-direction:column;justify-content:flex-end">
      <i style="height:${(h - czh).toFixed(1)}%;border-radius:${czh ? '0' : '2px 2px 0 0'}"></i>${czh ? `<i style="height:${czh.toFixed(1)}%;background:var(--red);border-radius:${h - czh > 0.5 ? '0' : '2px 2px 0 0'};order:-1"></i>` : ''}</button>`;
  }).join('');
  el.innerHTML = `
    <div class="vlh"><b>응답 시간 분포 <span class="mute">· ${fmtInt(data.length)}건</span></b><span class="mute">막대 하나는 응답 시간이 비슷한 요청 묶음입니다 &nbsp;<i class="sw" style="background:var(--red)"></i>느려진 원인을 찾은 요청 &nbsp;막대를 누르면 그 응답 시간대 요청만 아래 목록에 남습니다</span></div>
    <div class="hist" id="hist">${hist}</div>
    <div class="hax"><span>0s</span><span>${fmtMs(hi / 4)}</span><span>${fmtMs(hi / 2)}</span><span>${fmtMs(hi * 3 / 4)}</span><span>${fmtMs(hi)}+</span></div>
    <div class="vlh" style="margin-bottom:4px"><span class="mute" id="lstale"></span><span class="mute">${[data.length >= LF.limit ? `${LF.sort === 'tokens' ? '토큰 많은' : '최근'} ${fmtInt(LF.limit)}건까지만 받았습니다. 더 보려면 최대 건수를 늘리거나 기간을 좁히세요` : '', rows.length !== data.length ? `${fmtInt(rows.length)}건 표시` : ''].filter(Boolean).join(' · ')}</span></div>
    ${rows.length ? `<div class="scroll lstwrap"><table class="stack"><thead><tr><th class="ck"><span class="mute" title="회차 비교에 담기">비교</span></th><th>시작</th><th>요청</th><th>서비스</th><th class="num">응답</th><th class="num">토큰</th><th>원인</th></tr></thead><tbody>
    ${rows.map(t => `<tr class="row" tabindex="0" data-trace="${esc(t.trace_id)}">
      <td class="ck" data-l="비교"><input type="checkbox" data-pick="${esc(t.trace_id)}" aria-label="회차 비교에 담기"${picked.has(t.trace_id) ? ' checked' : ''}></td>
      <td data-l="시작" class="mono">${esc(fmtTime(t.started_us))}</td>
      <td data-l="요청" class="nmcell">${t.error ? '<span class="rid">오류</span>' : ''}${t.in_progress ? (t.background_in_progress ? '<span class="ip" title="응답은 끝났고 응답 뒤 작업이 아직 도는 중"><i></i>뒤 작업 중</span>' : '<span class="ip"><i></i>진행 중</span>') : ''}${t.incomplete ? '<span class="cn inc" title="끝 구간이 들어오지 않은 기록">끊김</span>' : ''}${t.cancelled ? '<span class="cn">중단</span>' : ''}${t.precheck_blocked ? '<span class="pcb">검사 차단</span>' : t.precheck_hits > 0 ? `<span class="pch">검사 ${esc(fmtInt(t.precheck_hits))}건</span>` : ''}${esc(t.root_name)}${t.query_preview ? `<div class="qp" title="${esc(t.query_preview)}">${esc(t.query_preview)}</div>` : ''}</td>
      <td data-l="서비스">${esc(svcLabel(t.service))}</td>
      <td data-l="응답" class="num">${t.in_progress && !t.background_in_progress ? `경과 ${esc(fmtMs(t.total_ms))}` : esc(fmtMs(t.total_ms))}${t.background_ms != null ? `<small class="bgt" title="응답을 보낸 뒤 마지막 작업이 끝날 때까지">뒤 작업 ${t.background_in_progress ? '경과 ' : ''}${esc(fmtMs(t.background_ms))}</small>` : ''}</td>
      <td data-l="토큰" class="num">${t.tokens_in || t.tokens_out ? `${esc(fmtK(t.tokens_in))} / ${esc(fmtK(t.tokens_out))}` : '—'}</td>
      <td data-l="원인"><span>${(t.causes || []).map(c => `<span class="rid" title="규칙 ${esc(c)}">${esc(RULES[c] || c)}</span>`).join('') || '<span class="mute">없음</span>'}</span></td></tr>`).join('')}
    </tbody></table></div>` : stateHtml('empty', '조건에 맞는 요청이 없습니다. 필터를 풀어 보세요.').replace('<button class="btn" data-act="retry">다시 시도</button>', '')}`;
}
document.addEventListener('click', e => {
  const hb = e.target.closest('#hist button');
  if (hb) {
    const {bins} = histBins(cache.list || []);
    const b = bins[+hb.dataset.bin];
    LF.bin = LF.bin && LF.bin[0] === b.lo ? null : [b.lo, b.hi];
    renderFilters(); renderList();
    return;
  }
  if (e.target.closest('td.ck')) return;
  const tr = e.target.closest('tr.row[data-trace]');
  if (tr) location.hash = `#/trace/${encodeURIComponent(tr.dataset.trace)}${tr.dataset.span ? `?span=${encodeURIComponent(tr.dataset.span)}` : ''}`;
});
document.addEventListener('keydown', e => {
  const tr = e.target.closest && e.target.closest('tr.row[data-trace]');
  if (tr && e.key === 'Enter') location.hash = `#/trace/${encodeURIComponent(tr.dataset.trace)}${tr.dataset.span ? `?span=${encodeURIComponent(tr.dataset.span)}` : ''}`;
});
function renderCbar() {
  const bar = $('cbar');
  if (!bar) return;
  bar.hidden = picked.size === 0;
  bar.innerHTML = `<span class="mute">회차 비교에 ${picked.size}건 담음</span>
    <button class="btn" data-act="unpick">비우기</button>
    <button class="btn pri" data-act="compare" ${picked.size < 2 ? 'disabled title="2건 이상 고르세요"' : ''}>회차 비교 열기</button>`;
}
document.addEventListener('click', e => {
  const b = e.target.closest('[data-act]');
  if (!b) return;
  if (b.dataset.act === 'unpick') { picked.clear(); renderCbar(); document.querySelectorAll('input[data-pick]').forEach(i => { i.checked = false; }); }
  if (b.dataset.act === 'compare' && picked.size >= 2) location.hash = `#/compare?ids=${[...picked].map(encodeURIComponent).join(',')}`;
});

/* ---------- 요청 한 건 ---------- */
ROUTES.trace = async (r, token) => {
  const id = r.arg;
  if (!id) { location.hash = '#/traces'; return; }
  cache.lastTrace = id;
  $('navTrace').href = `#/trace/${encodeURIComponent(id)}`;
  crumb(['요청 목록', '#/traces'], [id.slice(0, 12)]);
  view.innerHTML = loadingHtml();
  let d;
  try { d = await api(`/api/traces/${encodeURIComponent(id)}`); } catch (e) { if (token === gen) view.innerHTML = errorHtml(e); return; }
  if (token !== gen) return;
  const tr = d && (d.trace && d.trace.spans ? d.trace : d);
  const spans = (tr && tr.spans) || [];
  if (!spans.length) { view.innerHTML = (await storeDown()) ? stateHtml('store') : stateHtml('notfound'); return; }
  TV = {id, sel: r.q.get('span'), tab: r.q.get('span') ? 'span' : null, spans: [], logs: null, order: 'time'};
  if (!drawTraceData(id, d, false)) return;
  // 진행 중인 요청은 3초마다 다시 조회한다. 고른 구간·탭·스크롤은 유지하고, 끝나면 멈춘다
  const tm = setInterval(async () => {
    if (document.hidden || token !== gen) return;
    let nd;
    try { nd = await api(`/api/traces/${encodeURIComponent(id)}`); } catch (e) { return; }
    if (token !== gen || !nd) return;
    const y = window.scrollY, ry = document.getElementById('rows')?.scrollTop || 0;
    const live = drawTraceData(id, nd, true);
    window.scrollTo(0, y);
    const rows = document.getElementById('rows'); if (rows) rows.scrollTop = ry;
    if (!live) clearInterval(tm);
  }, 3000);
  timers.push(tm);
};
// 상세 화면의 보는 사람 상태. 다시 그려도 유지한다
let TV = {id: null, sel: null, tab: null, spans: [], logs: null, order: 'time'};
function drawTraceData(id, d, refresh) {
  const tr = d && (d.trace && d.trace.spans ? d.trace : d);
  const spans = (tr && tr.spans) || [];
  if (!spans.length) return false;
  const live = d.in_progress != null ? !!d.in_progress : spans.some(s => s.in_progress);
  const oldLogs = refresh ? $('p-logs') : null;
  renderTrace(id, spans, asList(d.causes || (d.trace && d.trace.causes)), asList(d.metrics || (d.trace && d.trace.metrics)), d.baseline || null, d.usual_total_ms, !!d.cancelled, asList(d.prechecks), live, oldLogs, asList(d.skills_used), d.tokens || null, {query: d.query, answer: d.answer, chatroom: d.chatroom_id, responseMs: d.total_ms, bgMs: d.background_ms, bgLive: !!d.background_in_progress});
  return live;
}

// 토큰 합계: 자손 포함 값이 있으면 그것, 없으면 자기 값
const tokTotal = s => {
  const a = s.attrs || {};
  return (s.tokens_in_total ?? (+a['gen_ai.usage.input_tokens'] || 0)) + (s.tokens_out_total ?? (+a['gen_ai.usage.output_tokens'] || 0));
};
function buildTree(spans, order = 'time') {
  const byId = new Map(spans.map(s => [s.span_id, s]));
  const kids = new Map();
  const roots = [];
  spans.forEach(s => {
    if (s.parent_id && byId.has(s.parent_id)) {
      if (!kids.has(s.parent_id)) kids.set(s.parent_id, []);
      kids.get(s.parent_id).push(s);
    } else roots.push(s);
  });
  const byStart = order === 'tokens' ? (a, b) => tokTotal(b) - tokTotal(a) || a.start_us - b.start_us : (a, b) => a.start_us - b.start_us;
  const out = [];
  const walk = (s, depth, parent) => {
    out.push({s, depth, parent});
    (kids.get(s.span_id) || []).sort(byStart).forEach(c => walk(c, depth + 1, s));
  };
  roots.sort(byStart).forEach(s => walk(s, 0, null));
  return out;
}
function firstTokenUs(s) {
  const ev = (s.events || []).find(e => e.name === 'first_token');
  if (ev && ev.ts_us) return ev.ts_us;
  const ttft = s.attrs && +s.attrs['app.llm.ttft_ms'];
  return ttft ? s.start_us + ttft * 1000 : null;
}
const spanTitle = s => {
  const layer = s.attrs && LAYER[s.attrs['app.agent.layer']];
  return layer ? `${s.name} · ${layer}` : s.name;
};

// 트리 위 요약 줄의 「오류 N개 [이전|다음]」. 키: 소문자 = 다음, Shift = 이전
const jumpHtml = (kind, label, n, key) => `<span class="tj"><button type="button" class="tgo" data-j="${kind}" data-d="1"${n ? '' : ' disabled'} title="첫 ${label} 구간으로">${label} <b>${esc(fmtInt(n))}</b>개</button><span class="seg"><button type="button" data-j="${kind}" data-d="-1"${n ? '' : ' disabled'} title="이전 ${label} (Shift+${key.toUpperCase()})" aria-label="이전 ${label}">이전</button><button type="button" data-j="${kind}" data-d="1"${n ? '' : ' disabled'} title="다음 ${label} (${key})" aria-label="다음 ${label}">다음</button></span></span>`;
let traceKeys = null; // 요청 한 건 화면이 그릴 때 채운다
document.addEventListener('keydown', e => {
  if (!traceKeys || parseHash().name !== 'trace' || e.ctrlKey || e.metaKey || e.altKey) return;
  if (e.target.closest && e.target.closest('input,textarea,select,[contenteditable]')) return;
  const k = {n: ['cz', 1], N: ['cz', -1], e: ['err', 1], E: ['err', -1]}[e.key];
  if (k) { e.preventDefault(); traceKeys(...k); }
});

function renderTrace(id, spans, causes, metrics, baseline, usual, cancelled, prechecks, live, oldLogs, skills = [], tokens = null, meta = {}) {
  COPY.length = 0; // 복사 버튼이 가리키는 원문. 다시 그릴 때마다 새로 채운다
  let rows = buildTree(spans, TV.order);
  const parents = new Set(spans.map(s => s.parent_id).filter(Boolean));
  const t0 = Math.min(...spans.map(s => s.start_us));
  const t1 = Math.max(...spans.map(s => s.start_us + s.duration_us));
  const T = Math.max(t1 - t0, 1);
  const pct = us => ((us - t0) / T) * 100;
  // 응답을 다 보낸 시각. 이 뒤로 이어진 구간(응답 뒤 작업)과 나눠 보이게 시간 막대마다 세로선을 긋는다
  const respLine = meta.bgMs != null ? `<b class="resp" style="left:${pct(t0 + meta.responseMs * 1000).toFixed(2)}%" title="응답 완료"></b>` : '';
  causes = [...causes].sort((a, b) => (SEV[a.severity] ?? 3) - (SEV[b.severity] ?? 3));
  const causeBy = new Map();
  causes.forEach(c => { if (!causeBy.has(c.span_id)) causeBy.set(c.span_id, []); causeBy.get(c.span_id).push(c); });
  const root = (rows.find(x => x.s.kind === 'server') || rows[0]).s;
  const byId = new Map(spans.map(s => [s.span_id, s]));
  const kids = new Map();
  spans.forEach(s => { if (s.parent_id && byId.has(s.parent_id)) (kids.get(s.parent_id) || kids.set(s.parent_id, []).get(s.parent_id)).push(s); });
  // 자손 수와 "하위에 오류·원인이 있는지"를 한 번에 센다
  const sub = new Map();
  const count = s => {
    if (sub.has(s.span_id)) return sub.get(s.span_id);
    const r = {n: 0, hot: !!s.error || causeBy.has(s.span_id)};
    (kids.get(s.span_id) || []).forEach(c => { const x = count(c); r.n += x.n + 1; r.hot = r.hot || x.hot; });
    sub.set(s.span_id, r);
    return r;
  };
  spans.forEach(count);
  // 자기 시간 = 구간 시간에서 자손 구간이 덮는 시간을 뺀 것. 부모는 자식 시간을 품으므로 "가장 오래 걸린 구간"은 이 값으로 고른다.
  // 직계 자식만 보지 않는다: 스트리밍 요청은 자식(클라이언트 호출)이 먼저 끝나고 손자(서버 처리)가 길게 이어진다
  const desc = s => (kids.get(s.span_id) || []).flatMap(c => [c, ...desc(c)]);
  const selfUs = s => {
    const iv = desc(s).map(c => [Math.max(c.start_us, s.start_us), Math.min(c.start_us + c.duration_us, s.start_us + s.duration_us)]).filter(([a, b]) => b > a).sort((a, b) => a[0] - b[0]);
    let cov = 0, end = -Infinity;
    iv.forEach(([a, b]) => { if (b <= end) return; cov += b - Math.max(a, end); end = b; });
    return s.duration_us - cov;
  };
  const slow = spans.map(s => [s, selfUs(s)]).filter(([, u]) => u > 0).sort((a, b) => b[1] - a[1]).slice(0, 3);
  // 하위 기록 없는 시간: 끝난 구간 안에서 자손 구간이 하나도 덮지 않은 빈칸. 대기인지 감싸지 않은 처리인지는 모르므로 이름을 붙이지 않는다.
  // 1초·부모 시간 30% 미만은 서버 사이 시계 차이로 생기는 빈칸과 섞여 그리지 않는다
  const holes = new Map();
  spans.forEach(s => {
    const d = desc(s), end = s.start_us + s.duration_us;
    if (s.in_progress || !d.length || d.some(c => c.in_progress)) return;
    const iv = d.map(c => [Math.max(c.start_us, s.start_us), Math.min(c.start_us + c.duration_us, end)]).filter(([a, b]) => b > a).sort((a, b) => a[0] - b[0]);
    const h = [];
    let at = s.start_us;
    [...iv, [end, end]].forEach(([a, b]) => { if (a - at >= Math.max(1e6, s.duration_us * 0.3)) h.push([at, a]); at = Math.max(at, b); });
    if (h.length) holes.set(s.span_id, h);
  });
  // 원인 카드는 규칙별로 묶는다. 묶음 안은 대상 구간 시간이 긴 순, 묶음 사이는 심각도(카드 색) 먼저, 그다음 대표의 시간 순
  const impact = c => (byId.get(c.span_id) || {duration_us: 0}).duration_us;
  const sev = g => Math.min(...g.map(c => SEV[c.severity] ?? 3));
  const czGroups = [...causes.reduce((m, c) => m.set(c.rule_id, [...(m.get(c.rule_id) || []), c]), new Map()).values()]
    .map(g => g.sort((a, b) => impact(b) - impact(a))).sort((a, b) => sev(a) - sev(b) || impact(b[0]) - impact(a[0]));
  TV.czOpen = TV.czOpen || new Set();
  const services = new Set(spans.map(s => s.service));
  let tin = 0, tout = 0;
  spans.forEach(s => { tin += +(s.attrs && s.attrs['gen_ai.usage.input_tokens']) || 0; tout += +(s.attrs && s.attrs['gen_ai.usage.output_tokens']) || 0; });
  const hasErr = spans.some(s => s.error);
  const st = hasErr ? `<span class="st bad">오류${causes.length ? ` · 원인 ${causes.length}` : ''}</span>`
    : causes.length ? `<span class="st">느림 · 원인 ${causes.length}</span>` : '<span class="st ok">정상</span>';
  showActual(baseline);
  crumb(['요청 목록', '#/traces'], [root.name]);

  const ticks = [0, .25, .5, .75, 1].map(f => `<span>${esc(fmtMs((T * f) / 1000))}</span>`).join('');
  const mini = rows.map((x, i) => {
    const s = x.s;
    return `<i style="left:${pct(s.start_us).toFixed(2)}%;width:${Math.max((s.duration_us / T) * 100, .4).toFixed(2)}%;top:${(8 + i * (82 / Math.max(rows.length, 1))).toFixed(1)}%;background:${KC[category(s)][1]}"></i>`;
  }).join('') + [...causeBy.keys()].map(sid => spans.find(s => s.span_id === sid)).filter(Boolean)
    .map(s => `<s style="left:${pct(s.start_us).toFixed(2)}%;width:${Math.max((s.duration_us / T) * 100, .4).toFixed(2)}%"></s>`).join('');

  view.innerHTML = `
    <div class="tsum">
      <span class="t">${esc(root.name)}</span>${st}${cancelled ? '<span class="st cn" title="사용자나 브라우저가 응답 도중 연결을 끊음">중단</span>' : ''}${prechecks.some(p => p.blocked) ? '<span class="st pcb">검사 차단</span>' : ''}${live ? (meta.bgLive ? '<span class="st ip" title="응답은 끝났고 응답 뒤 작업이 아직 도는 중"><i></i>뒤 작업 중</span>' : '<span class="st ip"><i></i>진행 중</span>') : ''}
      ${meta.bgMs != null ? `<span class="kv">응답<b>${esc(fmtMs(meta.responseMs))}</b></span><span class="kv" title="응답을 보낸 뒤 마지막 작업이 끝날 때까지">응답 뒤 작업${meta.bgLive ? ' 경과' : ''}<b>${esc(fmtMs(meta.bgMs))}</b></span>`
        : `<span class="kv">${live ? '경과' : '전체'}<b>${esc(fmtMs(T / 1000))}</b></span>`}
      ${usual != null ? `<span class="kv" title="고른 평소 기준으로 분석 API 가 계산한 값">평소<b>${esc(fmtMs(usual))}</b></span>` : ''}
      <span class="kv">서비스<b>${services.size}</b></span><span class="kv">구간<b>${spans.length}</b></span>
      ${tokens ? `<button type="button" class="kv kvbtn" id="tokBtn" aria-expanded="${!!TV.tokOpen}" title="토큰 자세히">토큰<b>${esc(fmtK(tokens.input))} / ${esc(fmtK(tokens.output))}</b> ${TV.tokOpen ? '▴' : '▾'}</button>`
        : tin || tout ? `<span class="kv">토큰<b>${esc(fmtK(tin))} / ${esc(fmtK(tout))}</b></span>` : ''}
      ${skills.length ? `<span class="kv skl">스킬 ${skills.map(k => `<span class="chip sk">${esc(k)}</span>`).join(' ')}</span>` : ''}
      <span class="kv">시작<b>${esc(fmtTime(t0))}</b></span>
      <span class="tid">${esc(id)}</span>
      ${meta.chatroom ? `<a class="kv thl" href="#/thread/${encodeURIComponent(meta.chatroom)}">이 대화 보기 →</a>` : ''}
    </div>
    ${qaHtml(meta, live)}
    ${tokens ? tokenComp(tokens) : ''}
    ${tokens ? `<div class="tokbox" id="tokBox"${TV.tokOpen ? '' : ' hidden'}>${tokenBox(tokens)}</div>` : ''}
    <div class="vtabs" role="tablist" aria-label="보기"><button role="tab" data-vw="tree">실행 트리</button><button role="tab" data-vw="chat">대화처럼 보기</button></div>
    <div class="convo" id="convo" hidden></div>
    <div class="mini" aria-label="전체 타임라인 미니맵">${mini}</div>
    <div class="ticks">${ticks}</div>
    <div class="body">
      <div class="tree">
        <div class="tsort"><span class="seg" id="treeSort"><button type="button" data-o="time" aria-pressed="${TV.order !== 'tokens'}">시간순</button><button type="button" data-o="tokens" aria-pressed="${TV.order === 'tokens'}">토큰 많은 순</button></span>
          <span class="seg" id="treeFold"><button type="button" data-f="open">모두 펼치기</button><button type="button" data-f="close">모두 접기</button></span></div>
        <div class="tsumry" id="treeSum">
          <span class="tsl"><span class="mute">가장 오래 걸린 구간</span>${slow.map(([x, u]) => `<button type="button" class="tgo" data-go="${esc(x.span_id)}" title="하위 구간 시간을 뺀 자기 시간">${esc(spanTitle(x))} <b>${esc(fmtMs(u / 1000))}</b></button>`).join('')}</span>
          <span class="tjump">${jumpHtml('err', '오류', spans.filter(x => x.error).length, 'e')}${jumpHtml('cz', '원인', causes.length, 'n')}</span></div>
        <div class="thead"><span>구간</span><span>타임라인</span><span style="text-align:right">시간</span></div>
        <div id="rows"></div>
        <div class="vl">
          <div class="vlh"><b>같은 시각 모델 서버 ${metricBadge(metrics)}</b><span class="mute"><i class="sw" style="background:var(--blue)"></i>모델 서버가 처리 중인 요청 수 &nbsp;<i class="sw" style="background:var(--amber)"></i>차례를 기다리는 요청 수 &nbsp;옅게 칠한 칸은 이 요청이 진행된 시간</span></div>
          <div class="fig" id="vfig"></div>
        </div>
      </div>
      <aside class="side">
        <div class="tabs" role="tablist"><button role="tab" data-p="causes">원인 ${causes.length}</button><button role="tab" data-p="span">구간 상세</button><button role="tab" data-p="logs">로그</button></div>
        <div class="pane" id="p-causes" role="tabpanel"></div>
        <div class="pane" id="p-span" role="tabpanel" hidden></div>
        <div class="pane" id="p-logs" role="tabpanel" hidden></div>
      </aside>
    </div>`;

  TV.spans = spans;
  let sel = TV.sel && spans.some(s => s.span_id === TV.sel) ? TV.sel
    : czGroups.length && byId.has(czGroups[0][0].span_id) ? czGroups[0][0].span_id : root.span_id;
  TV.sel = sel;
  // 접기 기본값: 요청의 큰 흐름(루트 → … → agent.run)만 펼쳐 agent.run 바로 아래(모델·도구 호출)까지 보이고,
  // 그보다 깊은 가지는 접는다. agent.run 이 없으면 서버 구간까지 가는 길을 흐름으로 본다.
  // 오류 구간과 처음 고른 구간(첫 원인 카드 또는 ?span=)까지 가는 길은 펼친다.
  // 처음 보는 가지에만 적용하므로, 진행 중 요청을 다시 그려도 사용자가 바꾼 펼침 상태는 그대로다
  TV.collapsed = TV.collapsed || new Set();
  TV.decided = TV.decided || new Set();
  const runs = spans.filter(s => s.name.startsWith('agent.run'));
  const flow = new Set();
  (runs.length ? runs : spans.filter(s => s.kind === 'server').concat(root)).forEach(s => {
    for (let p = s; p && !flow.has(p.span_id); p = byId.get(p.parent_id)) flow.add(p.span_id);
  });
  const fresh = new Set(spans.filter(s => sub.get(s.span_id).n && !TV.decided.has(s.span_id)).map(s => s.span_id));
  fresh.forEach(sid => { TV.decided.add(sid); if (!flow.has(sid)) TV.collapsed.add(sid); });
  spans.filter(s => s.error || s.span_id === sel).forEach(s => {
    for (let p = byId.get(s.parent_id); p; p = byId.get(p.parent_id)) if (fresh.has(p.span_id)) TV.collapsed.delete(p.span_id);
  });
  // 다시 그릴 때 로그 칸은 받아 둔 내용 그대로 옮겨 붙인다(다시 조회하지 않음)
  if (oldLogs) $('p-logs').replaceWith(oldLogs);
  // 접힌 구간의 하위는 그리지 않는다(rows 는 깊이 우선 순서)
  const visibleRows = () => {
    let hide = Infinity;
    return rows.filter(({s, depth}) => {
      if (depth > hide) return false;
      hide = TV.collapsed.has(s.span_id) ? depth : Infinity;
      return true;
    });
  };
  const drawRows = () => {
    // 시간순일 때만 빈칸 줄을 자식 줄 사이 제자리에 끼운다
    const out = [], open = [];
    const flush = o => out.push(...o.h.map(gap => ({gap, depth: o.depth + 1})));
    visibleRows().forEach(x => {
      while (open.length && x.depth <= open.at(-1).depth) flush(open.pop());
      const top = open.at(-1);
      if (top && x.depth === top.depth + 1) while (top.h.length && top.h[0][1] <= x.s.start_us) out.push({gap: top.h.shift(), depth: x.depth});
      out.push(x);
      if (TV.order === 'time' && holes.has(x.s.span_id) && !TV.collapsed.has(x.s.span_id)) open.push({depth: x.depth, h: [...holes.get(x.s.span_id)]});
    });
    while (open.length) flush(open.pop());
    $('rows').innerHTML = out.map(({s, depth, parent, gap}) => {
      if (gap) {
        const ms = (gap[1] - gap[0]) / 1000;
        return `<div class="gp" title="하위 구간이 기록되지 않은 시간 ${esc(fmtMs(ms))}. 기다린 시간일 수도, 구간으로 감싸지 않은 처리 시간일 수도 있습니다">
          <span class="nm">${'<span class="g"></span>'.repeat(depth)}<span class="cr"></span><span>하위 기록 없는 시간</span></span>
          <span class="lane">${respLine}<i class="gap" style="left:${pct(gap[0]).toFixed(2)}%;width:${Math.max(((gap[1] - gap[0]) / T) * 100, .3).toFixed(2)}%"></i></span>
          <span class="d">${esc(fmtMs(ms))}</span></div>`;
      }
      const nk = sub.get(s.span_id).n, shut = nk > 0 && TV.collapsed.has(s.span_id);
      const [kl, kc, kbg] = KC[category(s)];
      const tin = s.attrs && s.attrs['gen_ai.usage.input_tokens'], tout = s.attrs && s.attrs['gen_ai.usage.output_tokens'];
      const ft = firstTokenUs(s);
      const cz = causeBy.get(s.span_id);
      const newSvc = !parent || parent.service !== s.service;
      return `<button class="r${cz ? ' hot' : ''}${s.error ? ' bad' : ''}${s.span_id === sel ? ' on' : ''}" data-s="${esc(s.span_id)}" aria-pressed="${s.span_id === sel}"${nk ? ` aria-expanded="${!shut}"` : ''}>
        <span class="nm">${'<span class="g"></span>'.repeat(depth)}<span class="cr"${nk ? ` data-tog="${esc(s.span_id)}" title="${shut ? '하위 구간 펼치기 (→)' : '하위 구간 접기 (←)'}"` : ''} aria-hidden="true">${nk ? (shut ? '▸' : '▾') : ''}</span><span class="k" style="background:${kbg}">${esc(kl)}</span><span title="${esc(spanTitle(s))}">${esc(spanTitle(s))}</span>${s.background && !(parent && parent.background) ? '<span class="chip bgc" title="응답을 보낸 뒤에도 이어진 작업">응답 뒤</span>' : ''}${newSvc ? `<span class="chip">${esc(svcLabel(s.service))}</span>` : ''}${s.skill ? `<span class="chip sk">스킬 ${esc(s.skill)}</span>` : ''}${tin != null || tout != null ? `<span class="chip">${esc(fmtK(tin))}/${esc(fmtK(tout))}</span>` : ''}${parents.has(s.span_id) && (s.tokens_in_total || s.tokens_out_total) ? `<span class="chip sum" title="자손 구간 포함 합계 · 입력 ${esc(fmtInt(s.tokens_in_total))} · 출력 ${esc(fmtInt(s.tokens_out_total))}">Σ ${esc(fmtK(s.tokens_in_total))}/${esc(fmtK(s.tokens_out_total))}</span>` : ''}${cz ? `<i class="cz" title="원인 ${esc(cz.map(c => c.rule_id).join(', '))}"></i>` : ''}${shut ? `<span class="chip hid" title="접힌 하위 구간 ${esc(fmtInt(nk))}개${sub.get(s.span_id).hot ? ' · 오류나 원인 포함' : ''}">+${esc(fmtInt(nk))}${sub.get(s.span_id).hot ? ' !' : ''}</span>` : ''}</span>
        <span class="lane">${respLine}<i class="${s.in_progress ? 'open' : ''}" style="left:${pct(s.start_us).toFixed(2)}%;width:${Math.max((s.duration_us / T) * 100, .3).toFixed(2)}%;background-color:${s.error ? 'var(--red)' : kc}"></i>${ft ? `<u style="left:${pct(ft).toFixed(2)}%" title="첫 토큰 ${esc(fmtMs((ft - s.start_us) / 1000))}"></u>` : ''}</span>
        <span class="d">${esc(fmtMs(s.duration_us / 1000))}${s.in_progress ? '째' : ''}</span></button>`;
    }).join('');
  };
  const anyIo = spans.some(x => x.io);
  const drawSpan = () => {
    const s = spans.find(x => x.span_id === sel);
    if (!s) return;
    const [kl, , kbg] = KC[category(s)];
    const cz = causeBy.get(s.span_id) || [];
    const attrs = Object.entries(s.attrs || {}).sort(([a], [b]) => a.localeCompare(b));
    const evs = s.events || [];
    $('p-span').innerHTML = `
      <div><span class="k" style="background:${kbg}">${esc(kl)}</span> <b style="overflow-wrap:anywhere">${esc(spanTitle(s))}</b></div>
      <div class="mono" style="font-size:13px">${esc(fmtMs((s.start_us - t0) / 1000))} → ${esc(fmtMs((s.start_us + s.duration_us - t0) / 1000))} · ${esc(fmtMs(s.duration_us / 1000))} · ${esc(svcLabel(s.service))}${s.kind ? ` · ${esc(s.kind)}` : ''}</div>
      ${s.skill ? `<div>스킬 <span class="chip sk">${esc(s.skill)}</span></div>` : ''}
      ${parents.has(s.span_id) && (s.tokens_in_total || s.tokens_out_total) ? `<div class="mono" style="font-size:13px">Σ 토큰(자손 포함) 입력 ${esc(fmtInt(s.tokens_in_total))} · 출력 ${esc(fmtInt(s.tokens_out_total))}</div>` : ''}
      ${cz.length ? `<div>${cz.map(c => `<span class="rid" title="규칙 ${esc(c.rule_id)}">${esc(RULES[c.rule_id] || c.rule_id)}</span>`).join('')}</div>` : ''}
      ${s.error ? `<div class="errbox">${esc(s.error_message || '오류')}</div>` : ''}
      <div class="dist" id="spDist" hidden></div>
      ${kindHtml(s)}
      ${ioHtml(s, anyIo)}
      ${attrs.length || evs.length ? `<details class="devd"><summary>개발자용 세부 기록 ${esc(fmtInt(attrs.length + evs.length))}개 펼치기</summary>` : ''}
      ${attrs.length ? `<table class="attrs">${attrs.map(([k, v]) => `<tr><td>${esc(k)}</td><td>${esc(typeof v === 'object' ? JSON.stringify(v) : v)}</td></tr>`).join('')}</table>` : ''}
      ${evs.length ? `<div><b style="font-size:13px">이벤트</b><table class="attrs">${evs.map(ev => `<tr><td>${esc(ev.name)}</td><td>${ev.ts_us ? esc(`${ev.ts_us < s.start_us ? '' : '+'}${fmtMs((ev.ts_us - s.start_us) / 1000)}`) : ''}${ev.attrs && Object.keys(ev.attrs).length ? ` · ${esc(JSON.stringify(ev.attrs))}` : ''}</td></tr>`).join('')}</table></div>` : ''}
      ${attrs.length || evs.length ? '</details>' : ''}
`;
    loadDist(s);
  };
  // 사전 검사(금지어·개인정보) 카드는 원인 탭 맨 위. 누르면 그 검사 구간을 고른다
  const pcHtml = prechecks.map(p => {
    const pii = Object.entries(p.pii || {}).filter(([, n]) => n > 0);
    const words = asList(p.block_words);
    return `<button class="cause pc${p.blocked ? '' : ' pass'}" data-s="${esc(p.span_id)}">
      <b><span class="${p.blocked ? 'pcb' : 'pcok'}">${p.blocked ? '차단됨' : '통과'}</span>사전 검사${p.source ? ` · ${esc(p.source)}` : ''}</b>
      ${words.length ? `<span class="pcw">금지어 ${esc(fmtInt(p.block_word_count ?? words.length))}건 ${words.map(w => `<span class="chip">${esc(w)}</span>`).join(' ')}</span>` : '<span class="ex blx">금지어 없음</span>'}
      ${pii.length ? `<span class="ex blx">개인정보 ${esc(fmtInt(p.pii_total ?? pii.reduce((a, [, n]) => a + n, 0)))}건 · ${pii.map(([k, n]) => `${esc(PII[k] || k)} ${esc(fmtInt(n))}`).join(' · ')}</span>` : '<span class="ex blx">개인정보 없음</span>'}
      <em>검사한 글자 ${esc(fmtInt(p.text_chars))}자 · 구간으로 이동 →</em></button>`;
  }).join('');
  // 원인 문구가 규칙 이름으로 시작하면(예: "평소보다 느림: …") 이름표와 겹치므로 앞부분을 뺀다
  const stripRuleName = c => { const nm = RULES[c.rule_id]; return nm && c.message.startsWith(nm + ': ') ? c.message.slice(nm.length + 2) : c.message; };
  const causeCard = (c, n) => {
    const ev = Object.entries(c.evidence || {}).filter(([k]) => !BL_KEYS.includes(k)).map(([k, v]) => `${k} ${typeof v === 'object' ? JSON.stringify(v) : v}`).join(' · ');
    const target = byId.get(c.span_id);
    return `<button class="cause ${esc(c.severity)}" data-s="${esc(c.span_id)}"><b><span class="rid" title="규칙 ${esc(c.rule_id)}">${esc(RULES[c.rule_id] || c.rule_id)}</span>${n > 1 ? `<span class="ccount">${esc(fmtInt(n))}곳</span>` : ''}${c.provisional ? '<span class="prov" title="요청이 아직 진행 중이라 끝나면 바뀔 수 있다">진행 중 판정</span>' : ''}${esc(stripRuleName(c))}</b>
      ${ev ? `<span class="ex">근거: ${esc(ev)}</span>` : ''}
      ${baselineText(c.evidence) ? `<span class="ex blx">${esc(baselineText(c.evidence))}</span>` : ''}
      <em>${target ? `${esc(spanTitle(target))} · 구간으로 이동 →` : '구간 정보 없음'}</em></button>`;
  };
  // 묶음의 나머지는 한 줄씩: 메시지와 대상 구간
  const causeLine = c => {
    const target = byId.get(c.span_id);
    return `<button class="cause sub ${esc(c.severity)}" data-s="${esc(c.span_id)}"><b>${esc(c.message)}</b><em>${target ? `${esc(spanTitle(target))} · 구간으로 이동 →` : '구간 정보 없음'}</em></button>`;
  };
  $('p-causes').innerHTML = pcHtml + (causes.length ? czGroups.map(g => {
    if (g.length === 1) return causeCard(g[0], 1);
    const open = TV.czOpen.has(g[0].rule_id);
    return `<div class="cgrp">${causeCard(g[0], g.length)}
      <button type="button" class="lnk cmore" data-rule="${esc(g[0].rule_id)}" aria-expanded="${open}">${open ? '접기' : `나머지 ${esc(fmtInt(g.length - 1))}곳 펼치기`}</button>
      <div class="crest"${open ? '' : ' hidden'}>${g.slice(1).map(causeLine).join('')}</div></div>`;
  }).join('') : '<div class="note">걸린 원인 규칙이 없습니다. 구간 시간이 평소 범위 안이다.</div>');
  let cur = null;
  const logs = TV.logs || (TV.logs = traceLogs(id, t0, () => TV.spans.find(x => x.span_id === TV.sel)));
  const tab = p => {
    cur = p; TV.tab = p;
    view.querySelectorAll('.tabs button').forEach(b => b.setAttribute('aria-selected', b.dataset.p === p));
    $('p-causes').hidden = p !== 'causes'; $('p-span').hidden = p !== 'span'; $('p-logs').hidden = p !== 'logs';
    if (p === 'logs') logs.open();
  };
  // 로그 탭을 보는 중에 구간을 고르면 탭은 그대로 두고 그 구간 시간의 줄만 강조한다
  const reveal = sid => { for (let p = byId.get(sid); p && p.parent_id; p = byId.get(p.parent_id)) TV.collapsed.delete(p.parent_id); };
  const pick = (sid, scroll, keepTab) => {
    if (scroll) reveal(sid);
    sel = sid; TV.sel = sid; drawRows(); drawSpan();
    if (keepTab && cur === 'logs') logs.highlight(); else tab('span');
    if (scroll) { const b = view.querySelector(`.r[data-s="${CSS.escape(sid)}"]`); if (b) b.scrollIntoView({block: 'nearest', behavior: 'smooth'}); }
  };
  const toggle = (sid, open) => {
    if (open ?? TV.collapsed.has(sid)) TV.collapsed.delete(sid); else TV.collapsed.add(sid);
    drawRows();
    const b = view.querySelector(`.r[data-s="${CSS.escape(sid)}"]`);
    if (b) b.focus({preventScroll: true});
  };
  $('rows').addEventListener('click', e => {
    const t = e.target.closest('.cr[data-tog]');
    if (t) { toggle(t.dataset.tog); return; }
    const b = e.target.closest('.r'); if (b) pick(b.dataset.s, false, true);
  });
  // 키보드: → 펼치기, ← 접기
  $('rows').addEventListener('keydown', e => {
    const b = e.target.closest('.r[aria-expanded]');
    if (!b || (e.key !== 'ArrowRight' && e.key !== 'ArrowLeft')) return;
    e.preventDefault();
    toggle(b.dataset.s, e.key === 'ArrowRight');
  });
  $('treeFold').addEventListener('click', e => {
    const b = e.target.closest('button[data-f]');
    if (!b) return;
    TV.collapsed = b.dataset.f === 'open' ? new Set() : new Set(spans.filter(x => sub.get(x.span_id).n).map(x => x.span_id));
    if (b.dataset.f === 'close') reveal(sel); // 고른 구간은 보이게 둔다
    drawRows();
  });
  // 오류·원인 건너뛰기: 트리 순서(접힘과 무관)로 지금 고른 구간 다음·이전, 끝에서는 처음으로 돈다
  const jump = (kind, dir) => {
    const list = rows.map(x => x.s).filter(x => (kind === 'err' ? x.error : causeBy.has(x.span_id)));
    if (!list.length) return;
    const order = rows.map(x => x.s.span_id), cur = order.indexOf(sel);
    const after = list.filter(x => (dir > 0 ? order.indexOf(x.span_id) > cur : order.indexOf(x.span_id) < cur));
    const to = after.length ? (dir > 0 ? after[0] : after[after.length - 1]) : (dir > 0 ? list[0] : list[list.length - 1]);
    pick(to.span_id, true);
  };
  traceKeys = (kind, dir) => { if (TV.view !== 'chat') jump(kind, dir); };
  $('treeSum').addEventListener('click', e => {
    const g = e.target.closest('[data-go]');
    if (g) { pick(g.dataset.go, true); return; }
    const j = e.target.closest('[data-j]');
    if (j) jump(j.dataset.j, +j.dataset.d || 1);
  });
  // 실행 트리 ↔ 대화처럼 보기
  const setView = v => {
    TV.view = v;
    view.querySelectorAll('.vtabs button').forEach(b => b.setAttribute('aria-selected', b.dataset.vw === v));
    const chat = v === 'chat';
    ['.mini', '.ticks', '.body'].forEach(q => { view.querySelector(q).hidden = chat; });
    $('convo').hidden = !chat;
    if (chat) $('convo').innerHTML = convoHtml(spans, meta);
  };
  view.querySelector('.vtabs').addEventListener('click', e => { const b = e.target.closest('button[data-vw]'); if (b) setView(b.dataset.vw); });
  if ($('tokBtn')) $('tokBtn').addEventListener('click', () => {
    TV.tokOpen = !TV.tokOpen;
    $('tokBox').hidden = !TV.tokOpen;
    $('tokBtn').setAttribute('aria-expanded', TV.tokOpen);
    $('tokBtn').lastChild.textContent = TV.tokOpen ? ' ▴' : ' ▾';
  });
  $('treeSort').addEventListener('click', e => {
    const b = e.target.closest('button[data-o]');
    if (!b) return;
    TV.order = b.dataset.o;
    rows = buildTree(spans, TV.order);
    view.querySelectorAll('#treeSort button').forEach(x => x.setAttribute('aria-pressed', x === b));
    drawRows();
  });
  $('p-causes').addEventListener('click', e => {
    const m = e.target.closest('.cmore');
    if (m) {
      const open = !TV.czOpen.has(m.dataset.rule);
      if (open) TV.czOpen.add(m.dataset.rule); else TV.czOpen.delete(m.dataset.rule);
      m.nextElementSibling.hidden = !open;
      m.setAttribute('aria-expanded', open);
      m.textContent = open ? '접기' : `나머지 ${fmtInt(m.nextElementSibling.children.length)}곳 펼치기`;
      return;
    }
    const b = e.target.closest('.cause'); if (b && byId.has(b.dataset.s)) pick(b.dataset.s, true);
  });
  view.querySelector('.tabs').addEventListener('click', e => { const b = e.target.closest('button'); if (b) tab(b.dataset.p); });
  drawRows(); drawSpan(); tab(TV.tab || (causes.length || prechecks.length ? 'causes' : 'span'));
  setView(TV.view || 'tree');
  const fig = $('vfig');
  const draw = () => drawMetrics(fig, metrics, [t0, t1]);
  onResize(fig, draw);
}

/* 구간 종류별 상세: 검색·재정렬은 찾은 문서, 파일·파싱은 형식·크기 */
const fmtBytes = n => (n == null || isNaN(n) ? '—' : n < 1024 ? `${fmtInt(n)} B` : n < 1048576 ? `${(n / 1024).toFixed(1)} KB` : `${(n / 1048576).toFixed(1)} MB`);
const KIND_FIELDS = {
  search: [['app.es.mode', '방식'], ['app.es.target', '대상'], ['app.es.top_k', '가져올 수(top_k)'], ['app.es.results', '결과 수'], ['app.rerank.candidates', '후보 수'], ['app.rerank.results', '결과 수']],
  file: [['app.file.ext', '형식'], ['app.file.bytes', '크기', fmtBytes], ['app.file.chars', '글자 수', fmtInt], ['http.response.status_code', 'HTTP 상태']],
};
function kindHtml(s) {
  const n = s.name || '', a = s.attrs || {};
  const kind = n.startsWith('es.search') || n.startsWith('rerank') ? 'search' : n.startsWith('file.') || n.startsWith('parse') ? 'file' : null;
  if (!kind) return '';
  const kv = KIND_FIELDS[kind].filter(([k]) => a[k] != null && a[k] !== '').map(([k, l, f]) => `<span class="kv">${esc(l)}<b>${esc(f ? f(+a[k]) : a[k])}</b></span>`);
  let docs = null;
  try { docs = JSON.parse(a['app.retrieval.documents']); } catch (e) { /* 없거나 깨짐 */ }
  // 제목이 없는 검색(청크 검색·재정렬)은 청크 id 앞 8자로 보인다. 순서는 기록된 순위 그대로
  const docRows = Array.isArray(docs) ? docs.map((d, i) => {
    const title = d && d.title != null && d.title !== '' ? String(d.title) : d && d.id != null ? `청크 ${String(d.id).slice(0, 8)}` : '—';
    const v = d ? parseFloat(d.score) : NaN; // 점수가 숫자 문자열로 올 때도 있다
    const sc = isFinite(v) ? v.toFixed(3) : '—';
    const pv = d && d.preview != null && d.preview !== '' ? `<div class="dpv" title="${esc(d.preview)}">${esc(d.preview)}</div>` : '';
    return `<tr><td class="num">${i + 1}</td><td title="${esc(d && d.id != null ? `id ${d.id}` : '')}">${esc(title)}${pv}</td><td class="num">${esc(sc)}</td></tr>`;
  }) : [];
  const noDocs = Array.isArray(docs) && !docs.length;
  if (!kv.length && !docRows.length && !noDocs) return '';
  return `<div class="kind"><b style="font-size:13px">${kind === 'file' ? '파일' : n.startsWith('rerank') ? '재정렬' : '검색'}</b>
    ${kv.length ? `<div class="kinds">${kv.join('')}</div>` : ''}
    ${noDocs ? '<div class="mute">찾은 문서 없음</div>' : ''}
    ${docRows.length ? `<div class="mute">찾은 문서 ${+(a['app.es.results'] ?? a['app.rerank.results']) > docRows.length ? `앞 ${esc(fmtInt(docRows.length))}건만 기록` : `${esc(fmtInt(docRows.length))}건`}</div><table class="attrs docs"><thead><tr><th class="num">순위</th><th>제목</th><th class="num">점수</th></tr></thead><tbody>${docRows.join('')}</tbody></table>` : ''}</div>`;
}

/* 구간 상세의 같은 구간 시간 분포. API 가 없으면(404) 칸을 숨긴다 */
async function loadDist(s) {
  const el = $('spDist');
  if (!el || s.in_progress) return;
  const key = `${s.name}|${s.service}|${JSON.stringify(blParams())}`;
  TV.dist = TV.dist || new Map();
  let d = TV.dist.get(key);
  if (!d) {
    const q = new URLSearchParams({name: s.name || ''});
    if (s.service) q.set('service', s.service);
    if (TV.id) q.set('trace_id', TV.id);
    try { d = await api(`/api/stats/spans/distribution?${q}`); } catch (e) { d = e instanceof ApiError && e.kind === 'notfound' ? {missing: true} : {failed: e.message}; }
    TV.dist.set(key, d);
  }
  const cur = $('spDist');
  if (!cur || TV.sel !== s.span_id || d.missing || !d || typeof d !== 'object') return;
  cur.innerHTML = d.failed ? `<div class="note">시간 분포를 불러오지 못했다: ${esc(d.failed)}</div>` : distHtml(d, s.duration_us / 1000);
  cur.hidden = false;
}
function distHtml(d, ms) {
  const head = `<div class="vlh"><b style="font-size:13px">같은 구간 시간 분포</b><span class="mute">${esc(d.basis || '')}</span></div>`;
  const bins = asList(d.bins);
  if (!d.count || !bins.length) return head + `<div class="note">${esc(d.note || '비교할 기록이 없습니다')}</div>`;
  const W = 340, H = 60, n = bins.length, bw = W / n, mx = Math.max(1, ...bins.map(b => b.n || 0));
  // 칸 너비는 같게 그린다(API 칸 경계가 고르지 않을 수 있음). 값의 위치는 들어가는 칸 안에서 나눈다
  const xOf = v => {
    if (n === 1) return W / 2; // 값이 모두 같아 칸이 하나
    if (v <= bins[0].lo_ms) return 0;
    const i = bins.findIndex(b => v <= b.hi_ms);
    if (i < 0) return W;
    const b = bins[i];
    return (i + (b.hi_ms > b.lo_ms ? (v - b.lo_ms) / (b.hi_ms - b.lo_ms) : .5)) * bw;
  };
  const slow = d.p90_ms != null && ms > d.p90_ms;
  // 칸마다 끝/시작 비율이 같으면 로그 간격 칸이다. 칸을 같은 너비로 그리므로 가로축이 로그 축이 된다
  const ratios = bins.map(b => (b.lo_ms > 0 ? b.hi_ms / b.lo_ms : NaN));
  const logAxis = bins.length >= 3 && ratios.every(r => r > 1 && Math.abs(r / ratios[0] - 1) < 0.02);
  const bars = bins.map((b, i) => {
    const h = b.n ? Math.max((b.n / mx) * (H - 4), 1.5) : 0;
    return `<rect x="${(i * bw + .5).toFixed(1)}" y="${(H - h).toFixed(1)}" width="${Math.max(bw - 1, 1).toFixed(1)}" height="${h.toFixed(1)}" rx="1" fill="var(--slate)" opacity=".55"><title>${esc(`${fmtMs(b.lo_ms)}–${fmtMs(b.hi_ms)} · ${fmtInt(b.n)}건`)}</title></rect>`;
  }).join('');
  const vline = (v, dash) => (v == null ? '' : `<line x1="${xOf(v).toFixed(1)}" x2="${xOf(v).toFixed(1)}" y1="0" y2="${H}" stroke="var(--mute)" stroke-width="1" stroke-dasharray="${dash}"/>`);
  const x = xOf(ms).toFixed(1), mark = slow ? 'var(--red)' : 'var(--blue)';
  return head + `<svg class="dfig" viewBox="0 0 ${W} ${H + 6}" role="img" aria-label="${esc(`같은 구간 ${fmtInt(d.count)}건의 시간 분포. 이 구간 ${fmtMs(ms)}, p50 ${fmtMs(d.p50_ms)}, p90 ${fmtMs(d.p90_ms)}`)}">
      ${bars}<line x1="0" x2="${W}" y1="${H + .5}" y2="${H + .5}" stroke="var(--line)"/>${vline(d.p50_ms, '3 3')}${vline(d.p90_ms, '1 2')}
      <line x1="${x}" x2="${x}" y1="6" y2="${H}" stroke="${mark}" stroke-width="2"/><circle cx="${x}" cy="6" r="4" fill="${mark}"/></svg>
    <div class="dax"><span>${esc(fmtMs(d.min_ms))}</span>${logAxis ? '<span title="칸 경계가 일정한 비율로 늘어난다">로그 축</span>' : ''}<span>${esc(fmtMs(d.max_ms))}</span></div>
    <div class="dleg"><span><i class="dot" style="background:${mark}"></i>이 구간 <b>${esc(fmtMs(ms))}</b></span><span><i class="dash"></i>p50 <b>${esc(fmtMs(d.p50_ms))}</b></span><span><i class="dash dot2"></i>p90 <b>${esc(fmtMs(d.p90_ms))}</b></span></div>`;
}

function metricBadge(points) {
  if (!points || !points.length) return '';
  return points.some(p => p.source === 'trace_estimate') ? '<span class="est" title="모델 서버 지표 대신 trace 안의 동시 LLM 구간 수로 만든 근사치">추정 · trace 기반</span>' : '';
}
function drawMetrics(el, points, shade) {
  const W = el.clientWidth, H = el.clientHeight;
  if (!W) return;
  if (!points || !points.length) { el.innerHTML = '<div class="note" style="margin-top:8px">이 시각의 모델 서버 지표가 없습니다.</div>'; return; }
  const pts = [...points].sort((a, b) => a.ts_us - b.ts_us);
  let x0 = pts[0].ts_us, x1 = pts[pts.length - 1].ts_us;
  if (shade) { x0 = Math.min(x0, shade[0]); x1 = Math.max(x1, shade[1]); }
  if (x1 === x0) x1 = x0 + 1;
  const m = {l: 26, r: 8, t: 10, b: 18}, iw = W - m.l - m.r, ih = H - m.t - m.b;
  const ymax = Math.max(4, Math.ceil(Math.max(...pts.map(p => Math.max(p.running || 0, p.waiting || 0))) / 2) * 2);
  const x = us => m.l + ((us - x0) / (x1 - x0)) * iw, y = n => m.t + ih - (n / ymax) * ih;
  const path = k => pts.map((p, i) => `${i ? 'L' : 'M'}${x(p.ts_us).toFixed(1)},${y(p[k] || 0).toFixed(1)}`).join('');
  const grid = [0, ymax / 2, ymax].map(n => `<line x1="${m.l}" x2="${W - m.r}" y1="${y(n)}" y2="${y(n)}" stroke="var(--line)"/><text x="${m.l - 6}" y="${y(n) + 4}" text-anchor="end" font-size="11" fill="var(--mute)">${n}</text>`).join('');
  const sh = shade ? `<rect x="${x(shade[0]).toFixed(1)}" y="${m.t}" width="${Math.max(x(shade[1]) - x(shade[0]), 1).toFixed(1)}" height="${ih}" fill="var(--red)" opacity=".09"/>` : '';
  el.innerHTML = `<svg role="img" aria-label="모델 서버 처리 중·대기 요청 수">${sh}${grid}
    <path d="${path('running')}" fill="none" stroke="var(--blue)" stroke-width="2.5" stroke-linejoin="round"/>
    <path d="${path('waiting')}" fill="none" stroke="var(--amber)" stroke-width="2.5" stroke-linejoin="round"/>
    <text x="${m.l}" y="${H - 3}" font-size="11" fill="var(--mute)" font-family="JetBrains Mono,monospace">${esc(fmtTime(x0))}</text>
    <text x="${W - m.r}" y="${H - 3}" font-size="11" fill="var(--mute)" text-anchor="end" font-family="JetBrains Mono,monospace">${esc(fmtTime(x1))}</text></svg>`;
}

/* ---------- 요청 한 건: 로그 탭 ---------- */
// 고를 수 있는 로그 파일은 /api/logs/sources, 이 요청의 줄은 /api/traces/{id}/logs. 파일 선택은 localStorage 에 기억
const LOG_KEY = 'reqtrace.logfiles';
let logSources = null; // 화면을 떠나도 다시 받지 않는다
function savedLogFiles() { try { return JSON.parse(localStorage.getItem(LOG_KEY) || 'null'); } catch (e) { return null; } }
function saveLogFiles(v) { try { localStorage.setItem(LOG_KEY, JSON.stringify(v)); } catch (e) { /* 저장소 없음 */ } }
const LEVEL_CLS = {ERROR: 'err', CRITICAL: 'err', FATAL: 'err', WARNING: 'warn', WARN: 'warn'};
function traceLogs(traceId, t0, selSpan) {
  const el = () => $('p-logs');
  let loaded = false, archive = false, chosen = null, token = 0;
  const box = (title, msg) => `<div class="note"><b>${esc(title)}</b>${msg ? `<br>${esc(msg)}` : ''}</div>`;
  const disabledHtml = () => box('로그 폴더가 설정되지 않았습니다', '분석 서버에 로그 폴더를 지정하면 이 요청의 로그 줄을 여기서 본다.');
  function renderPicker(src) {
    const svcs = asList(src.services);
    const anyArchive = svcs.some(x => x.archive_available);
    return `<div class="lgpick">${svcs.map(x => `<div><span class="mute">${esc(svcLabel(x.service))}</span>
        ${asList(x.files_allowed).map(f => `<label><input type="checkbox" data-svc="${esc(x.service)}" data-file="${esc(f)}"${(chosen[x.service] || []).includes(f) ? ' checked' : ''}> ${esc(f)}</label>`).join('')}</div>`).join('')}
      ${anyArchive ? `<button class="btn" data-act="logarchive"${archive ? ' disabled' : ''}>${archive ? '지난 날짜 포함 중' : '지난 날짜도 찾기'}</button>` : ''}</div>
      <div id="lgbody"></div>`;
  }
  async function loadLines() {
    const my = ++token;
    const files = [...new Set(Object.values(chosen).flat())];
    const body = $('lgbody');
    if (!body) return;
    if (!files.length) { body.innerHTML = box('고른 로그 파일이 없습니다', '위에서 찾을 파일을 하나 이상 고른다.'); return; }
    body.innerHTML = loadingHtml('로그 찾는 중');
    let d;
    try {
      d = await api(`/api/traces/${encodeURIComponent(traceId)}/logs?files=${encodeURIComponent(files.join(','))}&archive=${archive ? 1 : 0}`);
    } catch (e) { if (my === token && $('lgbody')) $('lgbody').innerHTML = errorHtml(e); return; }
    if (my !== token || !$('lgbody')) return;
    if (!d || d.enabled === false) { $('lgbody').innerHTML = disabledHtml(); return; }
    const ids = asList(d.request_ids);
    if (!ids.length) { $('lgbody').innerHTML = box('이 요청의 요청 번호를 찾지 못했습니다', '추적 기록에 요청 번호가 없어 로그와 이을 수 없다.'); return; }
    // 시각 없는 줄(여러 줄 메시지의 뒷줄 등)은 앞줄 시각을 따라 그 자리에 둔다
    let last = -Infinity;
    const lines = asList(d.lines).map((l, i) => { if (l.ts_us != null) last = l.ts_us; return {l, i, k: l.ts_us != null ? l.ts_us : last}; })
      .sort((a, b) => a.k - b.k || a.i - b.i).map(x => x.l);
    const head = `<div class="mute">요청 번호 ${ids.map(r => `<span class="chip">${esc(r)}</span>`).join(' ')}${d.searched_files ? ` · 찾은 파일 ${esc(asList(d.searched_files).join(', ') || '없음')}` : ''}</div>
      ${d.truncated ? '<div class="note warnnote">줄이 많아 일부만 표시한다.</div>' : ''}`;
    if (!lines.length) { $('lgbody').innerHTML = head + box('찾은 로그 줄이 없습니다', archive ? '' : '오늘 파일에 없으면 「지난 날짜도 찾기」로 다시 찾는다.'); return; }
    $('lgbody').innerHTML = head + `<div class="lglines">${lines.map(l => {
      const lv = String(l.level || '').toUpperCase();
      return `<div class="lg ${LEVEL_CLS[lv] || ''}" data-ts="${l.ts_us != null ? esc(l.ts_us) : ''}">
        <span class="lgt">${l.ts_us != null ? esc(`${(l.ts_us - t0) / 1e6 >= 0 ? '+' : ''}${((l.ts_us - t0) / 1e6).toFixed(2)}s`) : ''}</span>
        <span class="lgl">${esc(lv)}</span><span class="lgf" title="${esc(svcLabel(l.service))}">${esc(l.file)}</span>
        <pre class="lgx">${esc(l.text)}</pre></div>`;
    }).join('')}</div>`;
    highlight();
  }
  function highlight() {
    const s = selSpan();
    if (!s) return;
    const a = s.start_us, b = s.start_us + s.duration_us;
    let first = null, n = 0;
    document.querySelectorAll('#lgbody .lg').forEach(r => {
      const ts = r.dataset.ts ? +r.dataset.ts : null;
      const on = ts != null && ts >= a && ts <= b;
      r.classList.toggle('in', on);
      if (on) { n++; first = first || r; }
    });
    const cap = $('lgsel');
    if (cap) cap.textContent = `${spanTitle(s)} 구간 안의 줄 ${n}개 강조`;
    const list = document.querySelector('#lgbody .lglines');
    if (first && list) list.scrollTop = first.offsetTop - list.offsetTop - 8; // 페이지가 아니라 로그 칸만 스크롤
  }
  async function open() {
    if (loaded) { highlight(); return; }
    loaded = true;
    el().innerHTML = loadingHtml();
    try { if (!logSources) logSources = await api('/api/logs/sources'); } catch (e) { loaded = false; el().innerHTML = errorHtml(e); return; }
    if (!logSources || logSources.enabled === false || !asList(logSources.services).length) { el().innerHTML = disabledHtml(); return; }
    const saved = savedLogFiles() || {};
    chosen = {};
    asList(logSources.services).forEach(x => {
      const allowed = asList(x.files_allowed);
      chosen[x.service] = (saved[x.service] || asList(x.files_default)).filter(f => allowed.includes(f));
    });
    el().innerHTML = `<div class="mute" id="lgsel"></div>` + renderPicker(logSources);
    el().onchange = e => {
      const c = e.target.closest('input[data-file]');
      if (!c) return;
      const sv = c.dataset.svc, f = c.dataset.file;
      chosen[sv] = (chosen[sv] || []).filter(x => x !== f).concat(c.checked ? [f] : []);
      saveLogFiles(Object.assign(savedLogFiles() || {}, {[sv]: chosen[sv]}));
      loadLines();
    };
    el().onclick = e => {
      const b = e.target.closest('[data-act=logarchive]');
      if (!b || archive) return;
      archive = true; b.disabled = true; b.textContent = '지난 날짜 포함 중';
      loadLines();
    };
    loadLines();
  }
  return {open, highlight};
}

/* ---------- 오류 ---------- */
// 필터는 서로 겹쳐 건다(AND). 주소 #/errors?service=&kind=&how=&range=&q= 에 남는다
const ERR_KINDS = [['tool', '도구'], ['llm', '모델 호출'], ['es', 'ES'], ['parse', '파일 변환'], ['db', 'DB'], ['http', '외부 호출'], ['other', '기타']];
const ERR_HOW = [['failed', '요청이 실패한 오류'], ['swallowed', '결과로 넘긴 오류'], ['cancelled', '사용자가 중단한 요청']];
const ERR_RANGES = [['1h', '1시간', 3600], ['24h', '24시간', 86400], ['7d', '7일', 7 * 86400]];
const EF_DEFAULT = {service: '', kind: '', how: ['failed', 'swallowed'], range: '24h', q: ''};
const EF = {...EF_DEFAULT, sel: 0};
const errHow = g => g.handling || (g.swallowed ? 'swallowed' : 'failed'); // 예전 응답에는 handling 이 없다
function efFromQuery(q) {
  if (![...q.keys()].length) return; // 주소에 없으면 이 화면에서 마지막으로 고른 값을 쓴다
  EF.service = q.get('service') || '';
  EF.kind = ERR_KINDS.some(([k]) => k === q.get('kind')) ? q.get('kind') : '';
  EF.how = q.has('how') ? q.get('how').split(',').filter(h => ERR_HOW.some(([k]) => k === h)) : [...EF_DEFAULT.how];
  EF.range = ERR_RANGES.some(([k]) => k === q.get('range')) ? q.get('range') : EF_DEFAULT.range;
  EF.q = q.get('q') || '';
}
function efToHash() {
  const p = new URLSearchParams();
  if (EF.service) p.set('service', EF.service);
  if (EF.kind) p.set('kind', EF.kind);
  if (EF.how.join(',') !== EF_DEFAULT.how.join(',')) p.set('how', EF.how.join(','));
  if (EF.range !== EF_DEFAULT.range) p.set('range', EF.range);
  if (EF.q) p.set('q', EF.q);
  const u = new URL(location.href);
  u.hash = `#/errors${p.toString() ? `?${p}` : ''}`;
  history.replaceState(null, '', u.pathname + u.search + u.hash);
}
ROUTES.errors = async (r, token) => {
  crumb(['오류']);
  efFromQuery(r.q);
  efToHash();
  view.innerHTML = `<div class="pad"><div class="chips" id="efil"></div><div id="ebox">${loadingHtml()}</div></div>`;
  let all = [];
  const pressed = b => `aria-pressed="${b}"`;
  const renderBar = () => {
    const svcs = [...new Set(all.map(g => g.service).concat(EF.service ? [EF.service] : []))].sort();
    $('efil').innerHTML = `
      <select id="efSvc" aria-label="서비스"><option value="">모든 서비스</option>${svcs.map(x => `<option value="${esc(x)}"${x === EF.service ? ' selected' : ''}>${esc(svcLabel(x))}</option>`).join('')}</select>
      <select id="efKind" aria-label="난 곳"><option value="">모든 구간 종류</option>${ERR_KINDS.map(([k, l]) => `<option value="${k}"${k === EF.kind ? ' selected' : ''}>${esc(l)}</option>`).join('')}</select>
      ${ERR_HOW.map(([k, l]) => `<button data-how="${k}" ${pressed(EF.how.includes(k))}>${esc(l)}</button>`).join('')}
      ${ERR_RANGES.map(([k, l]) => `<button data-erange="${k}" ${pressed(EF.range === k)}>최근 ${esc(l)}</button>`).join('')}
      <input id="efQ" type="search" placeholder="오류 메시지·구간·도구 이름" aria-label="오류 검색" value="${esc(EF.q)}">`;
  };
  const filtered = () => {
    const needle = EF.q.trim().toLowerCase();
    return all.filter(g => (!EF.service || g.service === EF.service) && (!EF.kind || (g.span_kind || 'other') === EF.kind)
      && EF.how.includes(errHow(g))
      && (!needle || [g.fingerprint, g.span_name, g.tool_name].some(v => String(v || '').toLowerCase().includes(needle))));
  };
  const render = () => {
    const groups = filtered();
    if (EF.sel >= groups.length) EF.sel = 0;
    const mx = Math.max(1, ...groups.flatMap(g => g.buckets || []));
    const g = groups[EF.sel];
    const kindLabel = k => (ERR_KINDS.find(([v]) => v === k) || ERR_KINDS[ERR_KINDS.length - 1])[1];
    const howTag = e => (errHow(e) === 'swallowed' ? '· <span class="swal">결과로 넘김</span>' : errHow(e) === 'cancelled' ? '· <span class="swal cnl">사용자 중단</span>' : '');
    $('ebox').innerHTML = groups.length ? `<div class="ebody">
        <div>
          <div class="vlh" style="margin-bottom:4px"><b>오류 묶음 <span class="mute">· ${groups.length}종</span></b><span class="mute">메시지의 숫자·경로·따옴표 안 값을 지우고 하나로 묶음</span></div>
          <div id="egs">${groups.map((e, i) => `<button class="eg${i === EF.sel ? ' on' : ''}" data-e="${i}" aria-pressed="${i === EF.sel}">
            <span><b>${esc(e.fingerprint)}</b><span class="mute">${esc(svcLabel(e.service))} · ${esc(kindLabel(e.span_kind))} · ${esc(e.span_name)} ${howTag(e)}</span></span>
            <span class="spark" aria-hidden="true">${(e.buckets || []).map(n => `<i style="height:${Math.max((n / mx) * 100, 6).toFixed(0)}%"></i>`).join('')}</span>
            <span class="num">${esc(fmtInt(e.count))}건</span></button>`).join('')}</div>
        </div>
        <div class="box" id="edet">${g ? errDetail(g) : ''}</div>
      </div>` : `<div class="state" role="status"><b>고른 조건에 맞는 오류가 없습니다</b><p>필터를 줄이거나 기간을 넓혀 보세요.</p><button class="btn" data-act="efclear">필터 지우기</button></div>`;
  };
  const load = async () => {
    $('ebox').innerHTML = loadingHtml();
    const now = Date.now() * 1000, span = ERR_RANGES.find(([k]) => k === EF.range)[2];
    const p = new URLSearchParams({cancelled: 'true', from: String(now - span * 1e6), to: String(now)});
    const d = await api(`/api/errors?${p}`);
    if (token !== gen) return;
    all = asList(d, 'groups', 'errors');
    const counted = all.filter(x => errHow(x) !== 'cancelled'); // 중단한 요청은 오류 수에 넣지 않는다
    $('navErr').textContent = counted.length ? `${counted.length}종 · ${fmtInt(counted.reduce((a, x) => a + (x.count || 0), 0))}건` : '';
    renderBar();
    if (!all.length) { $('ebox').innerHTML = await emptyHtml('이 기간에 수집된 오류가 없습니다. 오류가 난 요청이 들어오면 같은 종류끼리 묶어 보여 줍니다.'); return; }
    render();
  };
  renderBar();
  await load();
  const changed = () => { EF.sel = 0; efToHash(); render(); };
  view.onclick = e => {
    const b = e.target.closest('.eg');
    if (b) { EF.sel = +b.dataset.e; render(); return; }
    const f = e.target.closest('#efil button');
    if (f && f.dataset.how) {
      const h = f.dataset.how;
      EF.how = EF.how.includes(h) ? EF.how.filter(x => x !== h) : ERR_HOW.map(([k]) => k).filter(k => k === h || EF.how.includes(k));
      renderBar(); changed(); return;
    }
    if (f && f.dataset.erange) { EF.range = f.dataset.erange; EF.sel = 0; efToHash(); renderBar(); load().catch(err => { if (token === gen) $('ebox').innerHTML = errorHtml(err); }); return; }
    if (e.target.closest('[data-act=efclear]')) {
      const reload = EF.range !== EF_DEFAULT.range;
      Object.assign(EF, {...EF_DEFAULT, how: [...EF_DEFAULT.how], sel: 0});
      efToHash(); renderBar();
      if (reload) load().catch(err => { if (token === gen) $('ebox').innerHTML = errorHtml(err); }); else render();
    }
  };
  view.onchange = e => {
    if (e.target.id === 'efSvc') { EF.service = e.target.value; changed(); }
    if (e.target.id === 'efKind') { EF.kind = e.target.value; changed(); }
  };
  view.oninput = e => { if (e.target.id === 'efQ') { EF.q = e.target.value; changed(); } };
};
function errDetail(e) {
  return `<div style="display:flex;justify-content:space-between;gap:8px;flex-wrap:wrap;align-items:center">
      <span>${e.rule_id ? `<span class="rid" title="규칙 ${esc(e.rule_id)}">${esc(RULES[e.rule_id] || e.rule_id)}</span>` : '<span class="mute">걸린 규칙 없음</span>'}</span>
      <span class="mute">처음 ${esc(fmtTime(e.first_us))} · 마지막 ${esc(fmtTime(e.last_us))}</span></div>
    <h3 style="margin-top:10px">자동 분석</h3>
    <p style="font-size:14px">${esc(e.analysis || '분석 결과 없음')}</p>
    ${(e.chain || []).length ? `<b style="font-size:13px">오류가 이어진 경로</b><div class="chain">${e.chain.map(c => `<div>${esc(c)}</div>`).join('')}</div>` : ''}
    ${(e.trace_ids || []).length ? `<b style="font-size:13px">이 묶음의 요청</b><div class="links" style="margin-top:6px">${e.trace_ids.slice(0, 12).map(t => `<a href="#/trace/${encodeURIComponent(t)}">${esc(String(t).slice(0, 12))}</a>`).join('')}</div>` : ''}
    <div class="note" style="margin-top:12px">메시지는 숫자·경로·사용자 입력을 지운 형태만 묶는다. 원문은 해당 요청의 구간에서 500자 제한으로만 본다.</div>`;
}

/* ---------- 데이터 보안 ---------- */
// 요청 단위 집계만 보인다(사람별 화면 없음). 민감한 값은 종류·개수만, 값 자체는 어디에도 보이지 않는다.
// 문장은 처음 보는 사람이 읽는다고 보고 쓴다: 속성 이름·내부 용어 대신 뜻을 쓴다.
const SEC_RANGES = [['1h', '1시간', 3600, 300], ['24h', '24시간', 86400, 3600], ['7d', '7일', 7 * 86400, 86400]];
const SEC_PAGE = 30;
const SF = {range: '24h', service: '', grade: '', cond: null, shown: SEC_PAGE, from: null, to: null};  // from·to: 서비스 지도에서 넘긴 기간(µs)
const RISK = {high: ['위험 높음', 'pcb'], mid: ['위험 중간', 'pch'], low: ['위험 낮음', 'cn']};
const SEC_COLORS = ['var(--blue)', 'var(--amber)', 'var(--violet)', 'var(--green)'];
// [키, 이름, 설명, 이 단계 비율의 기준(앞 단계 키)]
const FUNNEL = [
  ['all', '들어온 요청 전체', '이 기간에 웹 서버로 들어온 요청', null],
  ['hit', '보내기 전 검사에서 걸린 요청', '금지어나 개인정보가 발견된 요청', 'all'],
  ['blocked', '그중 보내지 않고 막은 요청', '검사 결과로 처리를 멈춘 요청', 'hit'],
  ['external', '회사 밖으로 내용이 나간 요청', '외부 AI 모델·웹 검색·웹 페이지 읽기를 한 번이라도 쓴 요청', 'all'],
  ['external_sensitive', '그중 민감한 값도 들어 있던 요청', '회사 밖으로 나간 요청 가운데 민감한 값이 발견된 요청', 'external'],
];
const FUNNEL_TEST = {
  all: () => true, hit: r => r.precheck_hit, blocked: r => r.blocked, external: r => r.external_calls > 0,
  external_sensitive: r => r.external_calls > 0 && r.sensitive_total > 0,
};
function secFromQuery(q) {
  SF.from = SF.to = null;  // 지도에서 넘긴 기간은 그 링크로 열 때만 쓴다. 메뉴로 다시 들어오면 「최근 N」으로
  if (![...q.keys()].length) return;
  SF.range = SEC_RANGES.some(([k]) => k === q.get('range')) ? q.get('range') : '24h';
  SF.service = q.get('service') || '';
  const f = /^\d+$/.test(q.get('from') || '') ? +q.get('from') : null, t = /^\d+$/.test(q.get('to') || '') ? +q.get('to') : null;
  [SF.from, SF.to] = f != null && t != null && f < t ? [f, t] : [null, null];
}
// 지도에서 연 기간이면 그 시각 그대로, 아니면 「최근 N」
const secPeriod = () => (SF.from ? `${fmtTime(SF.from, true).slice(0, -3)} → ${fmtTime(SF.to, true).slice(0, -3)}` : `최근 ${SEC_RANGES.find(([k]) => k === SF.range)[1]}`);
function secToHash() {
  const p = new URLSearchParams();
  if (SF.range !== '24h') p.set('range', SF.range);
  if (SF.service) p.set('service', SF.service);
  if (SF.from) { p.set('from', String(SF.from)); p.set('to', String(SF.to)); }
  const u = new URL(location.href);
  u.hash = `#/security${p.toString() ? `?${p}` : ''}`;
  history.replaceState(null, '', u.pathname + u.search + u.hash);
}
// 칸 경계(5분·정시·자정)에 맞춰 시작해야 추이 막대가 시각 단위로 끊긴다
function secWindow() {
  if (SF.from) return [SF.from, SF.to];  // 서비스 지도와 같은 숫자가 나오게 지도가 쓴 기간 그대로
  const [, , span, step] = SEC_RANGES.find(([k]) => k === SF.range);
  const now = Date.now(), d = new Date(now - span * 1000);
  if (step === 300) { d.setSeconds(0, 0); d.setMinutes(Math.ceil(d.getMinutes() / 5) * 5); }
  else if (step === 3600) { if (d.getMinutes() || d.getSeconds() || d.getMilliseconds()) d.setHours(d.getHours() + 1); d.setMinutes(0, 0, 0); }
  else { d.setHours(0, 0, 0, 0); d.setDate(d.getDate() + 1); }
  return [d.getTime() * 1000, now * 1000];
}
const secDiff = (now, prev) => (prev == null ? '' : now === prev ? `직전 같은 길이 기간(${fmtInt(prev)})과 같음` : `직전 같은 길이 기간(${fmtInt(prev)})보다 ${fmtInt(Math.abs(now - prev))} ${now > prev ? '늘어남' : '줄어듦'}`);
const riskBadge = k => `<span class="${RISK[k][1]}">${esc(RISK[k][0])}</span>`;

ROUTES.security = async (r, token) => {
  crumb(['데이터 보안']);
  secFromQuery(r.q);
  secToHash();
  view.innerHTML = `<div class="pad sec">${loadingHtml()}</div>`;
  let d = null;
  const load = async () => {
    const [from, to] = secWindow();
    const p = new URLSearchParams({from: String(from), to: String(to)});
    if (SF.service) p.set('service', SF.service);
    const res = await api(`/api/security/report?${p}`);
    if (token !== gen) return;
    d = res;
    SF.cond = null; SF.grade = ''; SF.shown = SEC_PAGE;
    await render();
  };
  const render = async () => {
    const rows = asList(d.requests);
    const filters = secFilters(asList(d.services));
    if (!rows.length) {
      const empty = (await storeDown()) ? stateHtml('store')
        : stateHtml('empty', `${SF.service ? `「${svcLabel(SF.service)}」를 거친 ` : ''}요청이 ${secPeriod()} 동안 없습니다. ${SF.service ? '기간을 넓히거나 서비스를 「모든 서비스」로 바꿔 보세요' : '기간을 넓혀 보세요'}. 화면에서 질문을 보내면 몇 초 뒤 여기에 셉니다.`);
      if (token === gen) view.innerHTML = `<div class="pad sec">${filters}${empty}</div>`;
      return;
    }
    view.innerHTML = `<div class="pad sec">
      ${secKpis(d, rows)}
      ${filters}
      ${d.limited ? '<div class="note" style="margin-bottom:12px">이 기간에 요청이 많아 가장 최근 1,000건만 셌습니다. 기간을 줄이면 빠짐없이 셉니다.</div>' : ''}
      <div class="secmain">
        <section class="box secfun"><div class="vlh"><b>요청이 어디까지 갔나</b><span class="mute">줄을 누르면 아래 목록이 그 요청만 보입니다</span></div><div id="secFunnel">${secFunnel(d)}</div></section>
        ${secRules(d)}
      </div>
      <section id="secList" class="secblock">${secList(rows)}</section>
      <section class="secblock"><div class="vlh sech"><b>날짜·시간별 추이</b><span class="mute">${SF.from ? '지도에서 연 기간 시작부터 ' : '막대 하나가 '}${SF.range === '7d' ? '하루' : SF.range === '24h' ? '한 시간' : '5분'}${SF.from ? '씩 나눴습니다' : '입니다'}. 막대에 마우스를 올리면 숫자가 보입니다</span></div>
        <div class="trio">${secTrend(d, 'external', '회사 밖으로 나간 호출', '이 기간에 회사 밖으로 나간 호출이 없습니다. 외부 AI 모델을 고르거나 웹 검색이 켜진 질문이 들어오면 생깁니다.')}
          ${secTrend(d, 'blocked', '보내기 전 검사에서 막은 요청', '이 기간에 검사에서 막은 요청이 없습니다. 금지어가 들어간 질문이나 첨부를 보내면 생깁니다.')}
          ${secTrend(d, 'sensitive', '발견된 민감한 값', '이 기간에 발견된 민감한 값이 없습니다. 이메일 주소·전화번호 같은 값이 든 질문이 들어오면 생깁니다.')}</div></section>
      <div class="two secblock">${secUnchecked(d)}${secIo(d)}</div>
      <section class="secblock">${secTools(d)}</section>
      <div class="two secblock">${secTop(d, rows)}${secSearch(d)}</div>
      ${precheckSection(d.precheck || {})}
    </div>`;
    view.querySelectorAll('.trend [data-series]').forEach(el => onResize(el, () => drawSecStack(el, d)));
  };
  const relist = () => { $('secList').innerHTML = secList(asList(d.requests)); $('secFunnel').innerHTML = secFunnel(d); };
  const reload = () => { secToHash(); load().catch(err => { if (token === gen) view.innerHTML = `<div class="pad">${errorHtml(err)}</div>`; }); };
  await load();
  view.onclick = e => {
    const t = e.target;
    const range = t.closest('[data-srange]');
    if (range) { SF.range = range.dataset.srange; SF.from = SF.to = null; reload(); return; }
    const f = t.closest('[data-funnel]');
    if (f) { SF.cond = f.dataset.funnel === 'all' ? null : {funnel: f.dataset.funnel}; SF.shown = SEC_PAGE; relist(); $('secList').scrollIntoView({block: 'start'}); return; }
    const rt = t.closest('[data-route]');
    if (rt) { SF.cond = {route: rt.dataset.route}; SF.shown = SEC_PAGE; relist(); $('secList').scrollIntoView({block: 'start'}); return; }
    const g = t.closest('[data-grade]');
    if (g) { SF.grade = g.dataset.grade; SF.shown = SEC_PAGE; relist(); return; }
    if (t.closest('[data-act=secclear]')) { SF.cond = null; SF.grade = ''; SF.shown = SEC_PAGE; relist(); return; }
    if (t.closest('[data-act=secmore]')) { SF.shown += SEC_PAGE; relist(); return; }
    const row = t.closest('tr[data-t]');
    if (row && !t.closest('a')) location.hash = `#/trace/${encodeURIComponent(row.dataset.t)}`;
  };
  view.onchange = e => { if (e.target.id === 'secSvc') { SF.service = e.target.value; reload(); } };
};

function secFilters(services) {
  const svcs = [...new Set(services.concat(SF.service ? [SF.service] : []))].sort();
  return `<div class="chips secfil" role="group" aria-label="보는 범위">
    <span class="mute">기간</span>${SEC_RANGES.map(([k, l]) => `<button data-srange="${k}" aria-pressed="${!SF.from && SF.range === k}">최근 ${esc(l)}</button>`).join('')}
    ${SF.from ? `<button type="button" aria-pressed="true" title="서비스 지도에서 연 기간. 다른 기간 버튼을 누르면 돌아갑니다">지도에서 연 기간 ${esc(secPeriod())}</button>` : ''}
    <span class="mute" style="margin-left:10px">서비스</span>
    <select id="secSvc" aria-label="서비스"><option value="">모든 서비스</option>${svcs.map(x => `<option value="${esc(x)}"${x === SF.service ? ' selected' : ''}>${esc(svcLabel(x))}</option>`).join('')}</select>
    <span class="sp"></span><span class="mute">사람별로 모으지 않고 요청 한 건 단위로만 셉니다</span></div>`;
}

function secKpis(d, rows) {
  const eg = d.egress || {}, pv = d.prev || {};
  const high = rows.filter(x => x.risk === 'high').length;
  const sens = rows.reduce((a, x) => a + x.sensitive_total, 0);
  const masked = ((d.egress || {}).redacted || {}).total || 0;
  const kinds = {};
  asList(eg.egress).filter(x => x.kind !== 'internal_llm').forEach(x => { kinds[x.kind] = (kinds[x.kind] || 0) + x.calls; });
  const kindText = Object.entries(kinds).map(([k, n]) => `${EGRESS_KIND[k] || k} ${fmtInt(n)}`).join(' · ');
  return `<div class="kpis k5">
    <div class="kpi"><span>들어온 요청</span><b>${esc(fmtInt(rows.length))}</b><small class="n">${esc(secDiff(rows.length, pv.requests))}</small></div>
    <div class="kpi"><span>회사 밖으로 나간 호출</span><b>${esc(fmtInt(eg.external_calls))}</b><small class="n">${esc(kindText || '없음')}</small><small class="n">${esc(secDiff(eg.external_calls || 0, pv.external_calls))}</small></div>
    <div class="kpi"><span>위험이 높은 요청</span><b>${esc(fmtInt(high))}</b><small class="n">회사 밖으로 나갔고 민감한 값도 있던 요청</small><small class="n">${esc(secDiff(high, pv.high))}</small></div>
    <div class="kpi"><span>발견된 민감한 값</span><b>${esc(fmtInt(sens))}</b><small class="n">기록에서 가린 값 ${esc(fmtInt(masked))} · 검사에서 찾은 개인정보 ${esc(fmtInt(sens - masked))}</small></div>
    <div class="kpi"><span>질문·답변 원문 저장</span><b>${eg.content_enabled ? '켜짐' : '꺼짐'}</b><small class="n">${eg.content_enabled ? '일부 요청의 질문·답변 원문이 기록에 남아 있습니다' : '원문은 남기지 않고 글자 수만 셉니다'}</small></div>
  </div>`;
}

function secFunnel(d) {
  const by = Object.fromEntries(asList(d.funnel).map(s => [s.key, s.count]));
  const all = Math.max(1, by.all || 0);
  const on = SF.cond && SF.cond.funnel;
  return FUNNEL.map(([k, label, help, base]) => {
    const n = by[k] || 0;
    const ratio = base && by[base] ? `${FUNNEL.find(x => x[0] === base)[1].replace(/^그중 |^들어온 /, '')}의 ${fmtPct(n / by[base])}` : '';
    const sub = k === 'blocked' || k === 'external_sensitive';
    return `<button class="fun${sub ? ' sub' : ''}${(on || 'all') === k ? ' on' : ''}" data-funnel="${k}" aria-pressed="${(on || 'all') === k}" title="${esc(help)}">
      <span class="fl"><b>${esc(label)}</b><span class="mute">${esc(help)}</span></span>
      <span class="fb"><i style="width:${Math.max(n ? 1.5 : 0, (n / all) * 100).toFixed(1)}%"></i></span>
      <span class="fn"><b>${esc(fmtInt(n))}건</b><span class="mute">${esc(ratio)}</span></span></button>`;
  }).join('');
}

function secRules(d) {
  const defs = d.definitions || {};
  return `<section class="box secrules" aria-label="위험 등급을 정하는 기준">
    <b>위험 등급은 이렇게 정합니다</b>
    <p class="mute" style="margin:4px 0 8px">요청마다 아래 줄을 위에서부터 차례로 보고, 처음 맞는 줄의 등급을 붙입니다.</p>
    <ol>${asList(d.risk_rules).map(x => `<li>${riskBadge(x.level)}<span>${esc(x.text)}</span></li>`).join('')}</ol>
    ${defs.external ? `<p class="mute">${esc(defs.external)}</p>` : ''}${defs.sensitive ? `<p class="mute">${esc(defs.sensitive)}</p>` : ''}
  </section>`;
}

function secList(rows) {
  const c = SF.cond;
  const base = rows.filter(x => !c || (c.funnel ? FUNNEL_TEST[c.funnel](x) : (x.route || '(주소 기록 없음)') === c.route && x.external_calls > 0 && !x.prechecked));
  const shown = base.filter(x => !SF.grade || x.risk === SF.grade);
  const condText = !c ? '' : c.funnel ? FUNNEL.find(x => x[0] === c.funnel)[1] : `「${c.route}」로 들어와 검사 없이 회사 밖으로 나간 요청`;
  const count = k => base.filter(x => x.risk === k).length;
  const page = shown.slice(0, SF.shown);
  return `<div class="vlh sech"><b>요청 목록 <span class="mute">· ${esc(fmtInt(shown.length))}건${condText ? ` · ${esc(condText)}` : ''}</span></b>
      <span class="chips" style="margin:0">${[['', '모든 등급', base.length], ['high', '위험 높음', count('high')], ['mid', '위험 중간', count('mid')], ['low', '위험 낮음', count('low')]]
        .map(([k, l, n]) => `<button data-grade="${k}" aria-pressed="${SF.grade === k}">${esc(l)} ${esc(fmtInt(n))}</button>`).join('')}
      ${c || SF.grade ? '<button data-act="secclear">조건 지우기</button>' : ''}</span></div>
    ${page.length ? `<div class="scroll"><table class="seclist"><thead><tr><th>위험 등급</th><th>시각</th><th>들어온 주소(웹 서버)</th><th>이 등급이 된 이유</th><th class="num">회사 밖으로 보낸 글자</th><th>요청</th></tr></thead><tbody>
      ${page.map(x => `<tr data-t="${esc(x.trace_id)}"><td>${riskBadge(x.risk)}</td><td class="mono">${esc(fmtTime(x.started_us, true))}</td>
        <td class="mono">${esc(x.route || '(기록 없음)')}${x.external_calls && !x.prechecked ? '<div class="mute">보내기 전 검사 없이 나감</div>' : ''}</td>
        <td>${esc(x.reason)}${x.external_targets.length ? `<div class="mute">나간 곳: ${esc(x.external_targets.join(', '))}</div>` : ''}</td>
        <td class="num">${x.external_chars ? `${esc(fmtInt(x.external_chars))}자` : '—'}</td>
        <td><a href="#/trace/${encodeURIComponent(x.trace_id)}">자세히 보기</a></td></tr>`).join('')}</tbody></table></div>
      ${shown.length > page.length ? `<button class="btn" data-act="secmore" style="margin-top:8px">${esc(fmtInt(Math.min(SEC_PAGE, shown.length - page.length)))}건 더 보기 (남은 ${esc(fmtInt(shown.length - page.length))}건)</button>` : ''}`
      : '<div class="note">고른 조건에 맞는 요청이 없습니다. 「조건 지우기」를 누르면 모든 요청이 보입니다.</div>'}`;
}

// 종류가 4개를 넘으면 나머지를 하나로 묶는다(색은 순서대로 고정)
function secSeries(d, group) {
  const ss = asList(d.trend && d.trend.series).filter(s => s.group === group);
  if (ss.length <= 4) return ss;
  const rest = ss.slice(3);
  return [...ss.slice(0, 3), {group, key: 'rest', label: group === 'sensitive' ? '그 밖의 민감한 값' : '그 밖',
    values: rest[0].values.map((_, i) => rest.reduce((a, s) => a + s.values[i], 0)),
    total: rest.reduce((a, s) => a + s.total, 0), prev_total: rest.reduce((a, s) => a + s.prev_total, 0)}];
}
const SEC_UNIT = {external: '호출', blocked: '요청', sensitive: '값'};
function secTrend(d, group, title, empty) {
  const ss = secSeries(d, group);
  const total = ss.reduce((a, s) => a + s.total, 0), prev = ss.reduce((a, s) => a + s.prev_total, 0);
  const unit = group === 'sensitive' ? '개' : '건';
  const legend = ss.length > 1 ? `<div class="leg">${ss.map((s, i) => `<div><i class="sw" style="background:${SEC_COLORS[i]}"></i>${esc(s.label)}${group === 'sensitive' ? '의 개수' : ' 수'}입니다 — ${esc(fmtInt(s.total))}${unit} <span class="mute">(직전 같은 기간 ${esc(fmtInt(s.prev_total))}${unit})</span></div>`).join('')}</div>` : '';
  return `<div class="box trend"><b>${esc(title)}</b>
    <div class="tt"><b>${esc(fmtInt(total))}${unit}</b><span class="mute">${esc(secDiff(total, prev))}</span></div>
    ${total ? `<div class="fig" data-series="${group}"></div>${legend}` : `<p class="mute">${esc(empty)}</p>`}</div>`;
}
function drawSecStack(el, d) {
  const ss = secSeries(d, el.dataset.series), starts = asList(d.trend.starts), step = d.trend.step_s;
  const W = Math.max(240, el.clientWidth), H = 130, L = 28, B = 18, n = starts.length;
  const sums = starts.map((_, i) => ss.reduce((a, s) => a + s.values[i], 0));
  const mx = Math.max(1, ...sums), cw = (W - L) / Math.max(1, n), bw = Math.max(2, Math.min(28, cw - 2));
  const y = v => (H - B) - (v / mx) * (H - B - 8);
  const lab = us => { const t = new Date(us / 1000); return step >= 86400 ? `${pad2(t.getMonth() + 1)}-${pad2(t.getDate())}` : `${pad2(t.getHours())}:${pad2(t.getMinutes())}`; };
  const every = Math.ceil(n / Math.max(1, Math.floor((W - L) / 48)));
  let bars = '';
  starts.forEach((us, i) => {
    let acc = 0;
    const x = L + i * cw + (cw - bw) / 2;
    ss.forEach((s, k) => {
      const v = s.values[i];
      if (!v) return;
      const y0 = y(acc), y1 = y(acc + v);
      bars += `<rect x="${x.toFixed(1)}" y="${(y1 + (acc ? 1 : 0)).toFixed(1)}" width="${bw.toFixed(1)}" height="${Math.max(1, y0 - y1 - (acc ? 1 : 0)).toFixed(1)}" rx="2" fill="${SEC_COLORS[k]}"/>`;
      acc += v;
    });
    const tip = `${lab(us)}${step >= 86400 ? '' : ' 부터'} · ${ss.map(s => `${s.label} ${fmtInt(s.values[i])}`).join(' · ')}`;
    bars += `<rect x="${(L + i * cw).toFixed(1)}" y="0" width="${cw.toFixed(1)}" height="${H}" fill="transparent"><title>${esc(tip)}</title></rect>`;
  });
  const ticks = starts.map((us, i) => (i % every ? '' : `<text x="${(L + i * cw + cw / 2).toFixed(1)}" y="${H - 4}" text-anchor="middle">${esc(lab(us))}</text>`)).join('');
  el.innerHTML = `<svg width="${W}" height="${H}" role="img" aria-label="${esc(`${ss.map(s => `${s.label} ${s.total}`).join(', ')}`)}">
    <line x1="${L}" x2="${W}" y1="${y(0)}" y2="${y(0)}" stroke="var(--line)"/><line x1="${L}" x2="${W}" y1="${y(mx)}" y2="${y(mx)}" stroke="var(--line)" stroke-dasharray="3 3"/>
    <text x="${L - 4}" y="${y(mx) + 4}" text-anchor="end">${esc(fmtInt(mx))}</text><text x="${L - 4}" y="${y(0) + 4}" text-anchor="end">0</text>
    ${bars}${ticks}</svg>`;
}

function secUnchecked(d) {
  const u = d.unchecked || {};
  const head = '<div class="vlh sech"><b>보내기 전 검사 없이 나간 요청</b><span class="mute">회사 밖으로 나간 요청만 봅니다</span></div>';
  if (!u.external_requests) return `<section>${head}<p class="mute">이 기간에 회사 밖으로 나간 요청이 없습니다. 외부 AI 모델을 고르거나 웹 검색을 쓰는 질문이 들어오면, 검사를 거쳤는지 들어온 주소별로 여기에 셉니다.</p></section>`;
  const rows = asList(u.by_route);
  return `<section>${head}
    <p>회사 밖으로 나간 요청 <b>${esc(fmtInt(u.external_requests))}건</b> 중 보내기 전 검사(금지어·개인정보)를 거친 요청은 <b>${esc(fmtInt(u.prechecked))}건(${esc(fmtPct(u.ratio))})</b>입니다.</p>
    ${rows.length ? `<table><thead><tr><th>검사 없이 나간 요청이 들어온 주소(웹 서버)</th><th class="num">요청</th></tr></thead><tbody>
      ${rows.map(x => `<tr><td><button class="lnk mono" data-route="${esc(x.route)}" title="아래 목록에서 이 요청만 보기">${esc(x.route)}</button></td><td class="num">${esc(fmtInt(x.requests))}건</td></tr>`).join('')}</tbody></table>
      <p class="mute" style="margin-top:6px">주소를 누르면 요청 목록이 그 요청만 보입니다. 이 주소에 검사를 붙이면 이 숫자가 줄어듭니다.</p>`
      : '<p class="mute">회사 밖으로 나간 요청은 모두 검사를 거쳤습니다.</p>'}</section>`;
}

function secIo(d) {
  const io = d.io || {};
  const R = (d.egress || {}).redacted || {};
  const parts = [['input', 'AI 모델·도구에 넣은 글에서 나온 값', 'var(--blue)'], ['output', 'AI 모델·도구가 돌려준 글에서 나온 값', 'var(--amber)'],
    ['other', '그 밖의 기록(데이터베이스 조회문·주소·오류 문구 등)에서 나온 값', 'var(--violet)'],
    ['precheck', '사용자가 보낸 질문·첨부에서 보내기 전 검사가 찾은 개인정보', 'var(--green)'],
    ['unknown', '어느 글에서 나왔는지 기록이 없는 값', 'var(--slate)']].map(([k, l, c]) => [k, l, c, io[k] || 0]);
  const total = parts.reduce((a, p) => a + p[3], 0);
  const head = '<div class="vlh sech"><b>민감한 값이 나온 자리</b><span class="mute">들어간 글인지 나온 글인지</span></div>';
  if (!total) return `<section>${head}<p class="mute">이 기간에 발견된 민감한 값이 없습니다. 이메일 주소·전화번호 같은 값이 든 질문이 들어오면 어느 글에서 나왔는지 나눠 셉니다.</p></section>`;
  const noSplit = !io.input && !io.output && io.unknown;
  return `<section>${head}
    <div class="iobar" role="img" aria-label="${esc(parts.filter(p => p[3]).map(p => `${p[1]} ${p[3]}개`).join(', '))}">${parts.filter(p => p[3]).map(p => `<i style="flex:${p[3]};background:${p[2]}" title="${esc(`${p[1]} ${fmtInt(p[3])}개`)}"></i>`).join('')}</div>
    <div class="leg">${parts.map(p => `<div><i class="sw" style="background:${p[2]}"></i>${esc(p[1])}입니다 — ${esc(fmtInt(p[3]))}개</div>`).join('')}</div>
    ${noSplit ? '<div class="note" style="margin-top:8px">질문·답변 원문을 저장하지 않는 동안에는 값을 가린 자리가 기록에 남지 않아, 넣은 글인지 돌려준 글인지 나눌 수 없습니다. 개수만 셉니다.</div>' : ''}
    <p class="mute" style="margin-top:8px">기록을 저장하기 전에 가린 값 ${esc(fmtInt(R.total || 0))}개가 ${esc(fmtInt(R.requests || 0))}건의 요청에서 나왔습니다. 무엇이 가려졌는지는 남기지 않습니다.</p></section>`;
}

function secTools(d) {
  const rows = asList(d.tools);
  const head = '<div class="vlh sech"><b>어디로 얼마나 나갔나</b><span class="mute">나간 곳마다 호출 수와 보낸 글자 수</span></div>';
  if (!rows.length) return `${head}<p class="mute">이 기간에 AI 모델·웹 검색 호출이 없습니다.</p>`;
  const ext = rows.filter(x => x.kind !== 'internal_llm');
  return `${head}<div class="scroll"><table><thead><tr><th>종류</th><th>나간 곳(기록된 이름)</th><th class="num">호출</th><th class="num">보낸 글자 합계</th><th class="num">한 번에 보낸 글자<br>가운데값</th><th class="num">한 번에 보낸 글자<br>가장 많을 때</th><th class="num">이 호출 기록에서<br>가린 민감한 값</th><th class="num">민감한 값이 있던<br>요청 안의 호출</th></tr></thead><tbody>
    ${rows.map(x => {
      const inside = x.kind === 'internal_llm';
      const c = v => (inside ? '<span class="mute">회사 안</span>' : `${esc(fmtInt(v))}자`);
      return `<tr${inside ? ' class="in"' : ''}><td class="kind">${esc(EGRESS_KIND[x.kind] || x.kind)}</td><td class="mono">${esc(x.target)}</td><td class="num">${esc(fmtInt(x.calls))}</td>
        <td class="num">${c(x.chars_sent)}</td><td class="num">${c(x.chars_median)}</td><td class="num">${c(x.chars_max)}</td>
        <td class="num">${esc(fmtInt(x.erased))}</td><td class="num">${esc(fmtInt(x.sensitive_calls))}</td></tr>`;
    }).join('')}</tbody></table></div>
    <p class="mute" style="margin-top:6px">${ext.length ? '보낸 글자는 AI 모델에 넣은 글, 웹 검색어, 읽으려는 웹 주소의 글자 수입니다.' : '이 기간에는 회사 밖으로 나간 호출이 없고 회사 안 AI 모델만 썼습니다.'} 회사 안 AI 모델로 보낸 글자는 회사 밖으로 나가지 않으므로 세지 않습니다.</p>`;
}

function secTop(d, rows) {
  const by = Object.fromEntries(rows.map(x => [x.trace_id, x]));
  const top = asList(d.top).map(id => by[id]).filter(Boolean);
  const head = '<div class="vlh sech"><b>회사 밖으로 많이 보낸 요청 10건</b><span class="mute">누르면 요청 한 건 화면으로 갑니다</span></div>';
  if (!top.length) return `<section>${head}<p class="mute">이 기간에 회사 밖으로 글자를 보낸 요청이 없습니다.</p></section>`;
  const mx = Math.max(1, ...top.map(x => x.external_chars));
  return `<section>${head}${top.map((x, i) => `<a class="toprow" href="#/trace/${encodeURIComponent(x.trace_id)}">
      <span class="num">${i + 1}</span><span><span class="mono">${esc(x.route || '(기록 없음)')}</span><span class="mute tg">${esc(fmtTime(x.started_us, true))} · ${esc(x.external_targets.join(', '))}</span></span>
      <span class="tb"><i style="width:${((x.external_chars / mx) * 100).toFixed(1)}%"></i></span><span class="num">${esc(fmtInt(x.external_chars))}자</span>${riskBadge(x.risk)}</a>`).join('')}</section>`;
}

function secSearch(d) {
  const w = d.web_search || {};
  const on = (d.egress || {}).content_enabled;
  const head = '<div class="vlh sech"><b>웹 검색으로 나간 검색어</b><span class="mute">검색어 자체는 이 화면에 보이지 않습니다</span></div>';
  if (!w.calls) return `<section>${head}<p class="mute">이 기간에 웹 검색이 없습니다. 웹 검색이 켜진 질문이 들어오면 검색 횟수와 검색어 글자 수를 셉니다.</p></section>`;
  return `<section>${head}<div class="kpis k4">
      <div class="kpi"><span>웹 검색 횟수</span><b>${esc(fmtInt(w.calls))}</b></div>
      <div class="kpi"><span>검색어 글자 합계</span><b>${esc(fmtInt(w.query_chars_total))}자</b></div>
      <div class="kpi"><span>검색어 한 번 길이(가운데값)</span><b>${esc(fmtInt(w.query_chars_median))}자</b></div>
      <div class="kpi"><span>민감한 값을 가린 검색</span><b>${esc(fmtInt(w.sensitive_calls))}</b><small class="n">검색어에서 가린 것 ${on ? esc(fmtInt(w.sensitive_query_calls)) : '셀 수 없음'}</small></div></div>
    <p class="mute">「민감한 값을 가린 검색」은 검색어나 검색 결과 기록에서 민감한 값을 가린 검색입니다. ${on ? '검색어 원문이 필요하면 요청 한 건 화면에서 봅니다.' : '질문·답변 원문을 저장하지 않으므로 검색어는 기록에 없고, 검색어 안의 민감한 값은 셀 수 없습니다.'}</p></section>`;
}

function precheckSection(p) {
  const head = '<div class="vlh sech" style="margin-top:22px"><b>보내기 전 검사(금지어·개인정보)</b><span class="mute">찾은 개인정보 값은 남기지 않고 종류별 개수만 셉니다</span></div>';
  if (!p.checks) return head + '<p class="mute">이 기간에 보내기 전 검사 기록이 없습니다. 검사를 켠 화면에서 질문이나 첨부를 보내면 생깁니다.</p>';
  const bars = (rows, label, color) => {
    const mx = Math.max(1, ...rows.map(x => x[1]));
    return rows.length ? rows.map(([k, n]) => `<div class="hb"><span title="${esc(k)}">${esc(label(k))}</span><span><i style="width:${((n / mx) * 100).toFixed(1)}%;background:${color}"></i></span><span class="num">${esc(fmtInt(n))}</span></div>`).join('') : '<p class="mute">없음</p>';
  };
  const words = asList(p.block_words).map(x => [x.word, x.count]).sort((a, b) => b[1] - a[1]);
  const pii = asList(p.pii).map(x => [x.type, x.count]).sort((a, b) => b[1] - a[1]);
  const src = asList(p.by_source);
  return head + `<div class="kpis k3">
      <div class="kpi"><span>검사한 횟수</span><b>${esc(fmtInt(p.checks))}</b>${src.length ? `<small class="n">${src.map(x => `${esc(x.source)} ${esc(fmtInt(x.checks))}`).join(' · ')}</small>` : ''}</div>
      <div class="kpi"><span>보내지 않고 막은 횟수</span><b>${esc(fmtInt(p.blocked))}</b>${src.some(x => x.blocked) ? `<small class="n">${src.filter(x => x.blocked).map(x => `${esc(x.source)} ${esc(fmtInt(x.blocked))}`).join(' · ')}</small>` : ''}</div>
      <div class="kpi"><span>무언가 발견된 검사</span><b>${esc(fmtInt(p.with_hits))}</b><small class="n">검사의 ${esc(fmtPct(p.with_hits / p.checks))}</small></div>
    </div>
    <div class="two">
      <div><b style="font-size:14px">걸린 금지어별 횟수</b><div style="margin-top:8px">${bars(words, k => k, 'var(--blue)')}</div></div>
      <div><b style="font-size:14px">찾은 개인정보 종류별 개수</b><div style="margin-top:8px">${bars(pii, k => PII[String(k).toLowerCase()] || k, 'var(--amber)')}</div></div>
    </div>`;
}

/* ---------- 서비스 지도 ---------- */
ROUTES.map = async (r, token) => {
  crumb(['서비스 지도']);
  view.innerHTML = `<div class="pad">${loadingHtml()}</div>`;
  const d = await api('/api/service-map');
  if (token !== gen) return;
  const nodes = asList(d && d.nodes), edges = asList(d && d.edges);
  if (!nodes.length) { view.innerHTML = `<div class="pad">${await emptyHtml()}</div>`; return; }
  view.innerHTML = `<div class="pad">
    <div class="vlh"><b>서비스 지도</b><span class="mute">원 둘레의 빨간 부분은 그 서비스 요청 중 느려진 원인을 찾은 비율, 선 위 숫자는 평균 응답 시간입니다. 원을 누르면 그 서비스의 요청 목록으로 갑니다</span></div>
    <div class="map" id="map"></div></div>`;
  const mp = $('map');
  // 들어오는 선이 없는 곳에서 시작해 가장 긴 경로 깊이로 열을 나눈다
  const depth = new Map(nodes.map(n => [n.name, 0]));
  for (let i = 0; i < nodes.length; i++) edges.forEach(e => { if (depth.has(e.source) && depth.has(e.target) && e.source !== e.target) depth.set(e.target, Math.max(depth.get(e.target), Math.min(depth.get(e.source) + 1, nodes.length))); });
  const cols = [];
  nodes.forEach(n => { const k = depth.get(n.name); (cols[k] = cols[k] || []).push(n); });
  const layers = cols.filter(Boolean);
  const PAL = ['var(--slate)', 'var(--violet)', 'var(--green)', 'var(--blue)', 'var(--amber)'];
  const color = new Map();
  layers.forEach((c, i) => c.forEach((n, j) => color.set(n.name, i < 3 ? PAL[i] : PAL[(3 + j) % PAL.length])));
  const draw = () => {
    const W = mp.clientWidth;
    if (!W) return;
    const narrow = W < 640;
    const H = narrow ? Math.max(380, layers.length * 190) : Math.max(380, Math.max(...layers.map(c => c.length)) * 130);
    mp.style.height = `${H}px`;
    const pos = new Map();
    layers.forEach((c, i) => c.forEach((n, j) => {
      const a = (i + .5) / layers.length, b = (j + .5) / c.length;
      pos.set(n.name, narrow ? [b * W, a * H - 10] : [a * W, b * H - 14]);
    }));
    const R = narrow ? 24 : 30;
    const arc = (cx, cy, rr, f) => {
      if (f >= .999) return `M${cx},${cy - rr} A${rr},${rr} 0 1 1 ${cx - .01},${cy - rr}`;
      const a = f * 2 * Math.PI - Math.PI / 2;
      return `M${cx},${cy - rr} A${rr},${rr} 0 ${f > .5 ? 1 : 0} 1 ${(cx + rr * Math.cos(a)).toFixed(1)},${(cy + rr * Math.sin(a)).toFixed(1)}`;
    };
    const halo = 'style="paint-order:stroke;stroke:var(--bg);stroke-width:4px"';
    mp.innerHTML = `<svg role="img" aria-label="서비스 지도"><defs><marker id="ah" viewBox="0 0 10 10" refX="9" refY="5" markerUnits="userSpaceOnUse" markerWidth="10" markerHeight="10" orient="auto-start-reverse"><path d="M0,0L10,5L0,10z" fill="var(--slate)"/></marker></defs>
      ${edges.filter(e => pos.has(e.source) && pos.has(e.target)).map(e => {
        const [x1, y1] = pos.get(e.source), [x2, y2] = pos.get(e.target);
        const L = Math.hypot(x2 - x1, y2 - y1) || 1, ux = (x2 - x1) / L, uy = (y2 - y1) / L;
        const a = [x1 + ux * (R + 4), y1 + uy * (R + 4)], b = [x2 - ux * (R + 8), y2 - uy * (R + 8)];
        return `<line x1="${a[0]}" y1="${a[1]}" x2="${b[0]}" y2="${b[1]}" stroke="var(--line)" stroke-width="3" marker-end="url(#ah)"/>
          ${narrow ? `<text x="${a[0] + (b[0] - a[0]) * .62 + 6}" y="${a[1] + (b[1] - a[1]) * .62}" text-anchor="start" font-size="11" font-family="JetBrains Mono,monospace" fill="var(--mute)" ${halo}>${esc(fmtMs(e.avg_ms))}</text>` : `<text x="${(x1 + x2) / 2}" y="${(y1 + y2) / 2 - 7}" text-anchor="middle" font-size="12" font-family="JetBrains Mono,monospace" fill="var(--mute)" ${halo}>${esc(fmtMs(e.avg_ms))} · ${esc(fmtInt(e.calls))}회</text>`}`;
      }).join('')}
      ${nodes.map(n => {
        const [x, y] = pos.get(n.name);
        const f = Math.min(Math.max(n.cause_ratio || 0, 0), 1);
        return `<g class="node" data-svc="${esc(n.name)}" tabindex="0" role="link" aria-label="${esc(svcLabel(n.name))} 요청 목록" style="cursor:pointer">
          <circle cx="${x}" cy="${y}" r="${R}" fill="var(--bg)" stroke="${color.get(n.name)}" stroke-width="6"/>
          ${f > 0 ? `<path d="${arc(x, y, R, Math.max(f, .02))}" fill="none" stroke="var(--red)" stroke-width="6"/>` : ''}
          <text x="${x}" y="${y + 4}" text-anchor="middle" font-size="12" font-family="JetBrains Mono,monospace" fill="var(--ink)">${esc(fmtK(n.calls))}</text>
          <text x="${x}" y="${y + R + 18}" text-anchor="middle" font-size="14" font-weight="600" fill="var(--ink)" ${halo}>${esc(svcLabel(n.name))}</text>
          ${narrow ? `<text x="${x}" y="${y + R + 32}" text-anchor="middle" font-size="11" fill="var(--mute)" ${halo}>원인 ${esc(fmtPct(n.cause_ratio))}</text><text x="${x}" y="${y + R + 46}" text-anchor="middle" font-size="11" fill="var(--mute)" ${halo}>오류 ${esc(fmtPct(n.error_ratio))}</text>` : `<text x="${x}" y="${y + R + 34}" text-anchor="middle" font-size="12" fill="var(--mute)" ${halo}>원인 ${esc(fmtPct(n.cause_ratio))} · 오류 ${esc(fmtPct(n.error_ratio))}</text>`}</g>`;
      }).join('')}</svg>`;
  };
  onResize(mp, draw);
  const go = el => { LF.service = el.dataset.svc; LF.bin = null; location.hash = '#/traces'; };
  mp.addEventListener('click', e => { const g = e.target.closest('.node'); if (g) go(g); });
  mp.addEventListener('keydown', e => { const g = e.target.closest('.node'); if (g && e.key === 'Enter') go(g); });
};

/* ---------- 패키지 의존성: deps.js 가 덮어쓴다. 여기서는 주소를 요청 목록으로 돌리지 않게 자리만 잡는다 ---------- */
ROUTES.deps = async () => { crumb(['패키지 의존성']); view.innerHTML = `<div class="pad">${loadingHtml()}</div>`; };

/* ---------- 회차 비교 ---------- */
ROUTES.compare = async (r, token) => {
  crumb(['회차 비교']);
  const ids = (r.q.get('ids') || '').split(',').map(s => s.trim()).filter(Boolean);
  if (ids.length < 2) {
    view.innerHTML = `<div class="pad"><div class="state"><b>비교할 요청을 2건 이상 고르세요</b>
      <p>요청 목록에서 같은 질문을 보낸 요청의 왼쪽 칸을 체크하고 「회차 비교 열기」를 누르면 구간별 시간을 나란히 본다.</p>
      ${picked.size >= 2 ? `<button class="btn pri" data-act="compare">고른 ${picked.size}건 비교</button>` : '<a class="btn" href="#/traces" style="text-decoration:none">요청 목록으로</a>'}</div></div>`;
    return;
  }
  view.innerHTML = `<div class="pad">${loadingHtml()}</div>`;
  const d = await api('/api/compare', {trace_ids: ids});
  if (token !== gen) return;
  const rows = asList(d, 'rows').sort((a, b) => a.started_us - b.started_us);
  if (!rows.length) { view.innerHTML = `<div class="pad">${(await storeDown()) ? stateHtml('store') : stateHtml('notfound', '고른 요청의 구간 정보를 아직 찾을 수 없습니다.')}</div>`; return; }
  const keys = [];
  rows.forEach(x => Object.keys(x.segments || {}).forEach(k => { if (!keys.includes(k)) keys.push(k); }));
  const val = (x, k) => (x.segments || {})[k];
  const mins = keys.map(k => Math.min(...rows.map(x => val(x, k) ?? Infinity)));
  const maxs = keys.map(k => Math.max(...rows.map(x => val(x, k) ?? -Infinity)));
  const spr = keys.map((_, j) => (isFinite(maxs[j] - mins[j]) ? maxs[j] - mins[j] : 0));
  const top = spr.indexOf(Math.max(...spr));
  const ms = Math.max(...spr) || 1;
  view.innerHTML = `<div class="pad">
    <div class="vlh" style="margin-bottom:8px"><b>${rows.length}회 · 구간별 시간</b><span class="mute">칸 색이 진할수록 그 구간의 최솟값보다 오래 걸림</span></div>
    <div class="scroll"><table><thead><tr><th>회차</th>${keys.map(k => `<th class="num" title="${esc(k)}">${esc(segLabel(k))}</th>`).join('')}<th class="num">전체</th></tr></thead><tbody>
      ${rows.map((x, i) => `<tr><td><a href="#/trace/${encodeURIComponent(x.trace_id)}">${i + 1}회</a> <span class="mute mono">${esc(fmtTime(x.started_us))}</span></td>
        ${keys.map((k, j) => { const v = val(x, k); const f = v == null ? 0 : (v - mins[j]) / ms; return `<td class="num">${v == null ? '<span class="mute">—</span>' : `<span class="heat" style="background:color-mix(in srgb,var(--red) ${Math.round(f * 45)}%,transparent)">${esc(fmtMs(v))}</span>`}</td>`; }).join('')}
        <td class="num"><b>${esc(fmtMs(x.total_ms))}</b></td></tr>`).join('')}
    </tbody></table></div>
    ${spr[top] > 0 ? `<p class="mute" style="margin-top:10px">가장 크게 갈린 구간: <b>${esc(segLabel(keys[top]))}</b> (${esc(fmtMs(mins[top]))} ~ ${esc(fmtMs(maxs[top]))})</p>` : ''}</div>`;
};

/* ---------- 입력·출력 ---------- */
// 마크다운으로 그리지 않고 모두 글자로 보인다. 긴 내용은 접고, 복사 버튼을 단다.
// 메시지는 content·tool_calls 형식과 parts 형식을 모두 msgParts() 로 읽는다
const COPY = [];
const IO_FOLD = 800;
function foldText(text, cls = '', lim = IO_FOLD, lines = 14, more = '전체 보기') {
  const t = String(text ?? '');
  const long = t.length > lim || t.split('\n').length > lines;
  const i = COPY.push(t) - 1;
  return `<div class="iotext${long ? ' clip' : ''}"><pre class="${cls}">${esc(t)}</pre>${long ? `<button class="lnk" data-act="unfold" data-len="${t.length}" data-more="${esc(more)}">${esc(more)} (${esc(fmtInt(t.length))}자)</button>` : ''}</div>`;
}
const msgText = c => (Array.isArray(c) ? c.map(p => (typeof p === 'string' ? p : p && (p.text ?? JSON.stringify(p)))).join('\n') : typeof c === 'string' ? c : c == null ? '' : JSON.stringify(c, null, 2));
const ROLE = {system: '시스템', user: '사용자', human: '사용자', assistant: '모델', ai: '모델', tool: '도구 결과', function: '도구 결과'};
function ioValue(v) {
  if (Array.isArray(v) && v.length && v.every(m => m && typeof m === 'object' && 'role' in m)) {
    return `<div class="msgs">${v.map(m => {
      const role = String(m.role || '').toLowerCase();
      const {text: body, calls: cs} = msgParts(m);
      const calls = cs.map(c => {
        const args = typeof c.args === 'string' ? c.args : JSON.stringify(c.args ?? {}, null, 2);
        return `<div class="tc"><span class="mute">도구 호출</span> <b>${esc(c.name)}</b>${foldText(args, 'code')}</div>`;
      }).join('');
      const head = `${esc(ROLE[role] || role)}${m.name ? ` · ${esc(m.name)}` : ''}`;
      if (role === 'system') return `<details class="msg sys"><summary>${head} <span class="mute">${esc(fmtInt(body.length))}자 · 펼치기</span></summary>${foldText(body)}</details>`;
      return `<div class="msg ${esc(role)}"><div class="mh">${head}</div>${body ? foldText(body) : ''}${calls}</div>`;
    }).join('')}</div>`;
  }
  return foldText(typeof v === 'string' ? v : JSON.stringify(v, null, 2), 'code');
}
function ioHtml(s, anyIo) {
  if (!s.io) return `<div class="note">${anyIo ? '이 구간은 입력·출력 기록이 없습니다.' : '입력·출력 기록이 꺼져 있습니다(개발 서버 설정).'}</div>`;
  const part = (label, v) => {
    if (v == null) return '';
    const i = COPY.push(typeof v === 'string' ? v : JSON.stringify(v, null, 2)) - 1;
    return `<div class="io"><div class="ioh"><b>${label}</b><button class="lnk" data-copy="${i}">복사</button></div>${ioValue(v)}</div>`;
  };
  return part('입력', s.io.input) + part('출력', s.io.output);
}
/* ---------- 대화처럼 보기 ---------- */
// 메시지 한 개 → 글과 도구 호출. content(문자열·배열)·tool_calls 형식과 parts(type text·tool_call) 형식을 모두 읽는다
function msgParts(m) {
  const parts = asList(m && m.parts);
  const text = [msgText(m && m.content), ...parts.filter(p => p && (p.type === 'text' || p.type === 'tool_call_response'))
    .map(p => (p.type === 'text' ? p.content ?? p.text ?? '' : typeof p.response === 'string' ? p.response : JSON.stringify(p.response ?? '', null, 2)))].filter(Boolean).join('\n');
  const calls = [...asList(m && m.tool_calls).map(c => ({name: c.name || (c.function && c.function.name) || '', args: c.args ?? c.arguments ?? (c.function && c.function.arguments)})),
    ...parts.filter(p => p && p.type === 'tool_call').map(p => ({name: p.name || '', args: p.arguments}))];
  return {text, calls};
}
const isMsgs = v => Array.isArray(v) && v.length > 0 && v.every(m => m && typeof m === 'object' && 'role' in m);
const asText = v => (v == null ? '' : typeof v === 'string' ? v : JSON.stringify(v, null, 2));
const CV_FOLD = [360, 8, '더 보기'];
const cvItem = (cls, who, meta, body) => `<div class="cvi ${cls}"><div class="cvh"><b>${who}</b>${meta ? `<span class="mute">${meta}</span>` : ''}</div>${body}</div>`;
// 요청 한 건의 입력·출력 기록을 시간순으로: 질문 → 모델 → 도구 호출 → 도구 결과 → … → 답. 서브 에이전트는 안쪽으로 들여 쓴다
function convoHtml(spans, meta) {
  const byStart = (a, b) => a.start_us - b.start_us;
  const ids = new Set(spans.map(s => s.span_id));
  const kids = new Map();
  const roots = [];
  spans.forEach(s => { if (s.parent_id && ids.has(s.parent_id)) (kids.get(s.parent_id) || kids.set(s.parent_id, []).get(s.parent_id)).push(s); else roots.push(s); });
  const run = spans.find(s => s.name === 'agent.run' && s.io);
  const fold = t => foldText(t, '', ...CV_FOLD);
  const walk = list => list.sort(byStart).map(s => {
    const inner = walk(kids.get(s.span_id) || []);
    const cat = category(s), a = s.attrs || {}, io = s.io || {};
    if (cat === 'llm') {
      const ins = isMsgs(io.input) ? io.input : [];
      const outs = isMsgs(io.output) ? io.output.map(msgParts) : io.output != null ? [{text: asText(io.output), calls: []}] : [];
      const roles = ins.reduce((m, x) => { const r = ROLE[String(x.role).toLowerCase()] || x.role; m[r] = (m[r] || 0) + 1; return m; }, {});
      const last = [...ins].reverse().find(x => x.role !== 'system');
      const lastText = last ? msgParts(last).text : '';
      const text = outs.map(o => o.text).filter(Boolean).join('\n').trim();
      const calls = outs.flatMap(o => o.calls).map(c => c.name).filter(Boolean);
      const tin = a['gen_ai.usage.input_tokens'], tout = a['gen_ai.usage.output_tokens'];
      const sum = ins.length ? `입력 메시지 ${fmtInt(ins.length)}개(${Object.entries(roles).map(([r, n]) => `${r} ${n}`).join(' · ')})` : '';
      const body = !s.io ? '<div class="mute">입력·출력 기록 없음</div>'
        : `${sum ? `<div class="cvin"><span class="mute">${esc(sum)}</span>${lastText ? `<div class="cvlast" title="${esc(lastText.slice(0, 500))}">${esc(ROLE[String(last.role).toLowerCase()] || last.role)}: ${esc(lastText.replace(/\s+/g, ' ').slice(0, 160))}</div>` : ''}</div>` : ''}
          ${text ? fold(text) : ''}${calls.length ? `<div class="cvcall"><span class="mute">도구 호출 요청</span> ${calls.map(c => `<span class="chip">${esc(c)}</span>`).join(' ')}</div>` : ''}${!text && !calls.length ? '<div class="mute">출력 없음</div>' : ''}`;
      return cvItem('model', '모델', esc([s.name.replace(/^chat /, ''), LAYER[a['app.agent.layer']], fmtMs(s.duration_us / 1000), tin != null || tout != null ? `토큰 ${fmtK(tin)}/${fmtK(tout)}` : ''].filter(Boolean).join(' · ')), body) + inner;
    }
    if (cat === 'tool') {
      const name = a['gen_ai.tool.name'] || s.name.replace(/^execute_tool\s*/, '');
      const args = io.input ?? a['gen_ai.tool.call.arguments'];
      const res = io.output ?? a['gen_ai.tool.call.result'];
      return cvItem('call', '도구 호출', esc(name), args != null ? foldText(asText(args), 'code', ...CV_FOLD) : '<div class="mute">인자 기록 없음</div>')
        + inner
        + cvItem(`result${s.error ? ' bad' : ''}`, '도구 결과', esc([name, fmtMs(s.duration_us / 1000), s.error ? '오류' : ''].filter(Boolean).join(' · ')),
          `${s.error ? `<div class="errbox">${esc(s.error_message || '오류')}</div>` : ''}${res != null ? fold(asText(res)) : s.error ? '' : '<div class="mute">결과 기록 없음</div>'}`);
    }
    if (s.name.startsWith('subagent')) return `<div class="cvsub"><div class="cvsh">서브 에이전트 <b>${esc(a['app.agent.name'] || s.name.replace(/^subagent\s*/, ''))}</b><span class="mute">${esc(fmtMs(s.duration_us / 1000))}</span></div>${inner || '<div class="mute">기록 없음</div>'}</div>`;
    return inner;
  }).join('');
  const q = meta.query ?? (run && typeof run.io.input === 'string' ? run.io.input : null);
  const ans = meta.answer ?? (run && typeof run.io.output === 'string' ? run.io.output : null);
  const body = walk(roots);
  const anyIo = spans.some(s => s.io);
  return `<div class="cv">
    ${!anyIo ? '<div class="note">입력·출력 기록이 꺼져 있습니다(개발 서버 설정). 질문과 답만 보인다.</div>' : ''}
    ${q != null ? cvItem('user', '질문', '', fold(q)) : ''}
    ${body}
    ${ans != null ? cvItem('answer', '답', '', fold(ans)) : ''}
    ${q == null && ans == null && !body ? '<div class="note">보여 줄 입력·출력이 없습니다.</div>' : ''}</div>`;
}

function qaHtml(m, live) {
  const row = (label, v, key) => {
    const i = COPY.push(v) - 1;
    const open = TV.qa && TV.qa[key];
    return `<div class="qar${open ? ' open' : ''}" data-qa="${key}"><span class="qal">${label}</span><span class="qat">${esc(v)}</span>
      <button class="lnk" data-act="qa">${open ? '접기' : '펼치기'}</button><button class="lnk" data-copy="${i}">복사</button></div>`;
  };
  const rows = [];
  if (m.query) rows.push(row('질문', m.query, 'q'));
  if (m.answer) rows.push(row('답', m.answer, 'a'));
  else if (m.query && live) rows.push('<div class="qar"><span class="qal">답</span><span class="qat mute">생성 중</span></div>');
  return rows.length ? `<div class="qa">${rows.join('')}</div>` : '';
}
async function copyText(t, btn) {
  try { await navigator.clipboard.writeText(t); } catch (e) {
    const ta = document.createElement('textarea'); ta.value = t; document.body.appendChild(ta); ta.select();
    try { document.execCommand('copy'); } catch (e2) { /* 복사 불가 */ }
    ta.remove();
  }
  const old = btn.textContent; btn.textContent = '복사됨'; setTimeout(() => { btn.textContent = old; }, 1200);
}
document.addEventListener('click', e => {
  const c = e.target.closest('[data-copy]');
  if (c) { e.stopPropagation(); copyText(COPY[+c.dataset.copy] ?? '', c); return; }
  const u = e.target.closest('[data-act=unfold]');
  if (u) { const box = u.closest('.iotext'); const open = box.classList.toggle('clip'); u.textContent = open ? `${u.dataset.more || '전체 보기'} (${fmtInt(+u.dataset.len)}자)` : '접기'; return; }
  const q = e.target.closest('[data-act=qa]');
  if (q) {
    const r = q.closest('.qar'); const on = r.classList.toggle('open');
    TV.qa = Object.assign(TV.qa || {}, {[r.dataset.qa]: on});
    q.textContent = on ? '접기' : '펼치기';
  }
});

/* ---------- 대화 ---------- */
ROUTES.threads = async (r, token) => {
  crumb(['대화']);
  view.innerHTML = `<div class="pad">${loadingHtml()}</div>`;
  const d = await api('/api/threads');
  if (token !== gen) return;
  const rows = asList(d, 'threads', 'items');
  if (!rows.length) { view.innerHTML = `<div class="pad">${await emptyHtml('채팅방 번호가 있는 요청이 아직 없습니다.')}</div>`; return; }
  const cnt = v => (Array.isArray(v) ? v.length : v || 0);
  view.innerHTML = `<div class="pad">
    <div class="vlh" style="margin-bottom:6px"><b>대화 <span class="mute">· ${fmtInt(rows.length)}개</span></b><span class="mute">채팅방별로 요청을 묶음 · 누르면 그 대화의 요청들</span></div>
    <div class="scroll"><table><thead><tr><th>채팅방</th><th class="num">요청</th><th>기간</th><th class="num">합계 시간</th><th class="num">토큰</th><th class="num">오류</th><th class="num">원인</th><th>마지막 질문</th></tr></thead><tbody>
    ${rows.map(t => `<tr class="row" tabindex="0" data-thread="${esc(t.chatroom_id)}">
      <td class="mono">${esc(t.chatroom_id)}</td><td class="num">${esc(fmtInt(t.requests))}</td>
      <td class="mono">${esc(fmtTime(t.first_us))}${t.last_us && t.last_us !== t.first_us ? ` ~ ${esc(fmtTime(t.last_us))}` : ''}</td>
      <td class="num">${esc(fmtMs(t.total_ms))}</td><td class="num">${esc(fmtK(t.tokens_in))} / ${esc(fmtK(t.tokens_out))}</td>
      <td class="num">${cnt(t.errors) ? `<span class="rid">${esc(fmtInt(cnt(t.errors)))}</span>` : '0'}</td><td class="num">${esc(fmtInt(cnt(t.causes)))}</td>
      <td class="nmcell lq">${esc(t.last_query_preview || '')}</td></tr>`).join('')}
    </tbody></table></div></div>`;
};
document.addEventListener('click', e => {
  const tr = e.target.closest('tr.row[data-thread]');
  if (tr) location.hash = `#/thread/${encodeURIComponent(tr.dataset.thread)}`;
});
document.addEventListener('keydown', e => {
  const tr = e.target.closest && e.target.closest('tr.row[data-thread]');
  if (tr && e.key === 'Enter') location.hash = `#/thread/${encodeURIComponent(tr.dataset.thread)}`;
});
ROUTES.thread = async (r, token) => {
  const id = r.arg;
  if (!id) { location.hash = '#/threads'; return; }
  crumb(['대화', '#/threads'], [id]);
  view.innerHTML = `<div class="pad">${loadingHtml()}</div>`;
  const d = await api(`/api/threads/${encodeURIComponent(id)}`);
  if (token !== gen) return;
  const reqs = asList(d, 'requests').slice().sort((a, b) => a.started_us - b.started_us); // 배열 그대로 또는 {requests}
  if (!reqs.length) { view.innerHTML = `<div class="pad">${stateHtml('notfound', '이 대화의 요청을 찾을 수 없습니다.')}</div>`; return; }
  const tok = x => (x.tokens && typeof x.tokens === 'object' ? [x.tokens.input, x.tokens.output] : x.tokens != null ? [x.tokens, null] : [x.tokens_in, x.tokens_out]);
  const sumMs = reqs.reduce((a, x) => a + (x.total_ms || 0), 0);
  view.innerHTML = `<div class="pad">
    <div class="vlh" style="margin-bottom:10px"><b>${esc(id)} <span class="mute">· 요청 ${fmtInt(reqs.length)}건 · 합계 ${esc(fmtMs(sumMs))}</span></b><span class="mute">시간순 · 카드를 누르면 그 요청</span></div>
    <div class="thc">${reqs.map((x, i) => {
      const [ti, to] = tok(x);
      const cz = asList(x.causes);
      const ans = x.answer ?? x.answer_preview ? String(x.answer ?? x.answer_preview) : '';
      return `<a class="tcard${x.error ? ' bad' : ''}" href="#/trace/${encodeURIComponent(x.trace_id)}">
        <div class="tch"><span class="mono">${i + 1}. ${esc(fmtTime(x.started_us))}</span>${x.error ? '<span class="rid">오류</span>' : ''}${x.in_progress ? '<span class="ip"><i></i>진행 중</span>' : ''}
          ${cz.map(c => `<span class="rid" title="규칙 ${esc(c)}">${esc(RULES[c] || c)}</span>`).join('')}
          <span class="tcm">${esc(fmtMs(x.total_ms))}${ti != null ? ` · 토큰 ${esc(fmtK(ti))}${to != null ? ` / ${esc(fmtK(to))}` : ''}` : ''}</span></div>
        <div class="tcq"><span class="qal">질문</span><span>${esc(x.query || '(질문 기록 없음)')}</span></div>
        <div class="tca"><span class="qal">답</span><span>${ans ? esc(ans.slice(0, 240)) + (ans.length > 240 ? '…' : '') : `<span class="mute">${x.in_progress ? '생성 중' : '(답 기록 없음)'}</span>`}</span></div></a>`;
    }).join('')}</div></div>`;
};

const LAYER_LABEL = {main: '메인 LLM', in_tool: '도구 안 LLM', subagent: '서브 에이전트'};
// 요청 한 건 요약 줄의 토큰 칸을 누르면 펼치는 상자. /api/traces/{id} 의 tokens
// 요청 한 건의 토큰 구성: 어디서(메인·서브 에이전트·도구 안 모델) 썼는지와 무엇으로(새 입력·캐시 입력·출력) 썼는지를 막대 두 줄로
function tokenComp(t) {
  const total = (t.input || 0) + (t.output || 0);
  if (!total) return '';
  const pct = n => `${((n / total) * 100).toFixed(n / total < 0.1 ? 1 : 0)}%`;
  const row = (title, parts) => {
    const ps = parts.filter(x => x.n > 0);
    return `<div class="tcr"><span class="tct">${esc(title)}</span>
      <span class="tcb">${ps.map(x => `<i style="flex:${x.n} 0 0;background:${x.c}" title="${esc(`${x.l} ${fmtInt(x.n)} (${pct(x.n)})`)}"></i>`).join('')}</span>
      <span class="tcl">${ps.map(x => `<span><i class="sw" style="background:${x.c}"></i>${esc(x.l)} <b>${esc(fmtK(x.n))}</b> ${esc(pct(x.n))}</span>`).join('')}</span></div>`;
  };
  const LC = {main: 'var(--teal)', subagent: 'var(--violet)', in_tool: 'var(--green)'};
  const where = asList(t.by_layer).map(x => ({l: LAYER_LABEL[x.layer] || x.layer, n: (x.input || 0) + (x.output || 0), c: LC[x.layer] || 'var(--slate)'}));
  const cache = Math.min(t.cache_read || 0, t.input || 0);
  const what = [
    {l: '새로 읽은 입력', n: (t.input || 0) - cache, c: 'var(--tin)'},
    {l: '캐시에서 읽은 입력', n: cache, c: 'color-mix(in srgb,var(--tin) 35%,var(--bg))'},
    {l: t.reasoning > 0 ? `출력(추론 ${fmtK(t.reasoning)} 포함)` : '출력', n: t.output || 0, c: 'var(--tout)'},
  ];
  return `<div class="tcomp"><div class="tch"><b>토큰 ${esc(fmtK(total))}</b><span class="mute">모델 호출 ${esc(fmtInt(t.llm_calls))}번 · 막대에 마우스를 올리면 정확한 수</span></div>
    ${where.length ? row('어디서 썼나', where) : ''}${row('무엇으로 썼나', what)}</div>`;
}

function tokenBox(t) {
  const bar = (rows, label) => {
    const mx = Math.max(1, ...rows.map(x => (x.input || 0) + (x.output || 0)));
    return rows.map(x => `<div class="tkr"><span class="tkl" title="${esc(label(x))}">${esc(label(x))}</span>
      <span class="tbar"><i style="width:${(((x.input || 0) / mx) * 100).toFixed(2)}%;background:var(--tin)"></i><i style="width:${(((x.output || 0) / mx) * 100).toFixed(2)}%;background:var(--tout)"></i></span>
      <span class="tkv">입력 ${esc(fmtInt(x.input))} · 출력 ${esc(fmtInt(x.output))} · ${esc(fmtInt(x.llm_calls))}회</span></div>`).join('');
  };
  const head = [`입력 <b>${esc(fmtInt(t.input))}</b>`, `출력 <b>${esc(fmtInt(t.output))}</b>`, `LLM 호출 <b>${esc(fmtInt(t.llm_calls))}</b>회`];
  if (t.cache_read > 0) head.push(`캐시에서 읽은 입력 <b>${esc(fmtInt(t.cache_read))}</b>`);
  if (t.reasoning > 0) head.push(`추론 <b>${esc(fmtInt(t.reasoning))}</b>`);
  const u = t.usual_first_call_input;
  const layers = asList(t.by_layer), tools = asList(t.by_tool);
  return `<div class="tkh"><span>${head.join(' · ')}</span><span class="mute"><i class="sw" style="background:var(--tin)"></i>입력 <i class="sw" style="background:var(--tout)"></i>출력</span></div>
    <div class="tkcols">
      ${layers.length ? `<div><span class="mute">호출 위치별</span>${bar(layers, x => LAYER_LABEL[x.layer] || x.layer)}</div>` : ''}
      ${tools.length ? `<div><span class="mute">도구별 (도구 안 LLM)</span>${bar(tools, x => x.tool)}</div>` : ''}
    </div>
    ${t.first_call_input != null ? `<div class="tkf">깔리는 입력: 첫 호출 입력 <b>${esc(fmtInt(t.first_call_input))}</b>${u && u.median != null ? ` · 평소 중앙값 ${esc(fmtInt(u.median))}(표본 ${esc(fmtInt(u.samples))}건)` : ''}<span class="mute"> · 질문과 무관하게 들어가는 프롬프트·도구 설명의 크기를 짐작하는 값</span></div>` : ''}`;
}

/* ---------- 스킬 점검 ---------- */
// 직원이 쓰는 스킬·플러그인의 위험 요소를 보여 주고(고치는 건 사용자), 업무별·인기 스킬을 추천한다. 요청 추적 데이터와 별개
const SEV_KO = {high: '높음', mid: '중간', low: '낮음'};
const safeUrl = u => (/^https?:\/\//i.test(String(u || '')) ? String(u) : null);
const extLink = (u, text) => { const h = safeUrl(u); return h ? `<a href="${esc(h)}" target="_blank" rel="noopener noreferrer">${esc(text)}</a>` : esc(text); };
const SK = {result: null, category: '', q: '', url: ''};
async function skillsCheck(payload) {
  if (FIX) return fixture('/api/skills/check', {});
  let res;
  try {
    res = payload instanceof FormData
      ? await fetch('/api/skills/check', {method: 'POST', body: payload})
      : await fetch('/api/skills/check', {method: 'POST', headers: {'Content-Type': 'application/json', Accept: 'application/json'}, body: JSON.stringify(payload)});
  } catch (e) { throw new ApiError('offline', '분석 서버에 연결할 수 없습니다'); }
  if (!res.ok) {
    // 분석 API 의 한국어 오류 문구를 그대로 보인다
    let msg = `HTTP ${res.status}`;
    try { const j = await res.json(); const dt = j.detail ?? j.message ?? j.error; msg = typeof dt === 'string' ? dt : dt && (dt.message || dt.msg) || JSON.stringify(dt ?? j); } catch (e) { /* 본문 없음 */ }
    throw new ApiError('http', msg);
  }
  return res.json();
}
// 처음 쓰는 사람이 바로 결과를 볼 수 있게 위험 정도가 다른 공개 스킬 셋을 예시로 둔다
// 위험 분류 이름(rules.yaml 의 kind)을 처음 보는 사람이 읽을 말로
const SKILL_KIND_KO = {auto_exec: '확인 없이 실행', exec: '명령 실행', network: '외부와 주고받음', secret: '비밀 값 읽기', destructive: '삭제',
  remote_write: '원격에 쓰기', privilege: '권한 올리기', obfuscation: '숨긴 내용', prompt_injection: '모델에게 위험한 지시', broad_permission: '넓은 권한'};
const SKILL_EXAMPLES = [
  {label: 'PDF 다루기 스킬 (위험 거의 없음)', url: 'https://github.com/anthropics/skills/tree/main/skills/pdf'},
  {label: '브라우저 자동화 도구 (주의 몇 건)', url: 'https://github.com/microsoft/playwright-cli'},
  {label: '브라우저 에이전트 (위험 많음)', url: 'https://github.com/vercel-labs/agent-browser'},
];
ROUTES.skills = async (r, token) => {
  crumb(['스킬 점검']);
  view.innerHTML = `<div class="pad skl2">
    <section class="skc">
      <div class="vlh"><b>스킬·플러그인 점검</b><span class="mute">위험 요소만 보여 준다 · 고치는 것은 사용하는 사람이 한다</span></div>
      <form class="skform" id="skUrlForm"><input id="skUrl" type="url" placeholder="https://github.com/소유자/저장소" aria-label="GitHub 주소" value="${esc(SK.url)}"><button class="btn pri" type="submit">점검</button></form>
      <div class="skex"><span class="mute">처음이면 예시로 눌러 보세요</span>${SKILL_EXAMPLES.map(x => `<button type="button" class="btn" data-ex="${esc(x.url)}" title="${esc(x.url)}">${esc(x.label)}</button>`).join('')}</div>
      <form class="skform" id="skZipForm"><label class="mute" for="skZip">또는 zip 파일</label><input id="skZip" type="file" accept=".zip,application/zip"><button class="btn" type="submit">올려서 점검</button></form>
      <div id="skResult">${SK.result ? '' : '<div class="note">GitHub 주소를 넣거나 zip 을 올리면 파일을 읽어 위험 요소를 찾는다. 실행하지는 않는다.</div>'}</div>
    </section>
    <aside class="skr">
      <div class="vlh"><b>업무별 추천</b><span class="mute">설치 수 순</span></div>
      <div class="chips" id="skCats"></div>
      <form class="skform" id="skSearch"><input id="skQ" type="search" placeholder="이름·설명 검색" aria-label="추천 검색" value="${esc(SK.q)}"><button class="btn" type="submit">찾기</button></form>
      <div id="skList">${loadingHtml()}</div>
    </aside></div>`;
  if (SK.result) renderSkillResult(SK.result);
  view.querySelectorAll('[data-ex]').forEach(b => { b.onclick = () => { $('skUrl').value = b.dataset.ex; runCheck({url: b.dataset.ex}, b.dataset.ex); }; });
  $('skUrlForm').onsubmit = e => { e.preventDefault(); const u = $('skUrl').value.trim(); if (u) runCheck({url: u}, u); };
  $('skZipForm').onsubmit = e => {
    e.preventDefault();
    const f = $('skZip').files[0];
    if (!f) { $('skResult').innerHTML = '<div class="note">올릴 zip 파일을 고른다.</div>'; return; }
    const fd = new FormData(); fd.append('file', f); runCheck(fd, f.name);
  };
  $('skSearch').onsubmit = e => { e.preventDefault(); SK.q = $('skQ').value.trim(); loadRecommend(token); };
  $('skCats').onclick = e => { const b = e.target.closest('button[data-cat]'); if (b) { SK.category = b.dataset.cat; loadRecommend(token); } };
  $('skList').onclick = e => {
    const b = e.target.closest('[data-check]');
    if (!b) return;
    SK.url = b.dataset.check; $('skUrl').value = SK.url;
    window.scrollTo({top: 0, behavior: 'smooth'});
    runCheck({url: SK.url}, SK.url);
  };
  loadRecommend(token);
};
let checkSeq = 0;
async function runCheck(payload, label) {
  const my = ++checkSeq;
  if (!(payload instanceof FormData)) SK.url = payload.url;
  $('skResult').innerHTML = loadingHtml(`점검 중 · ${label}`);
  try {
    const d = await skillsCheck(payload);
    if (my !== checkSeq || !$('skResult')) return;
    SK.result = d; renderSkillResult(d);
  } catch (e) {
    if (my !== checkSeq || !$('skResult')) return;
    SK.result = null;
    $('skResult').innerHTML = e instanceof ApiError && e.kind === 'http'
      ? `<div class="state err" role="status"><b>점검할 수 없습니다</b><p>${esc(e.message)}</p></div>` // 분석 API 문구 그대로
      : errorHtml(e).replace(/<button class="btn" data-act="retry">다시 시도<\/button>/, '');
  }
}
const skipText = x => `${x.file}: ${x.reason}${x.partial ? '(나머지는 검사함)' : ''}`;
function skillSummaryText(d) {
  const f = asList(d.findings), a = asList(d.auto_exec), sk = asList(d.skipped), sm = d.summary || {};
  return [`스킬 점검: ${d.source || ''}`, `읽은 파일 ${d.files_scanned ?? '-'}개 · 높음 ${sm.high || 0} · 중간 ${sm.mid || 0} · 낮음 ${sm.low || 0}`,
    ...(sk.length ? ['', '검사하지 못한 파일:', ...sk.map(x => `- ${skipText(x)}`)] : []),
    ...(a.length ? ['', '확인 없이 실행되는 것:', ...a.map(x => `- ${typeof x === 'string' ? x : `${x.title_ko || x.kind || ''} (${x.file || ''}${x.line ? `:${x.line}` : ''})${x.value ? ` ${x.value}` : ''}`}`)] : []),
    ...(f.length ? ['', '위험 목록:', ...f.map(x => `- [${SEV_KO[x.severity] || x.severity}] ${x.file}${x.line ? `:${x.line}` : ''} ${x.title_ko}`)] : []),
    ...(asList(d.notes).length ? ['', '검사 한계:', ...asList(d.notes).map(n => `- ${n}`)] : [])].join('\n');
}
function renderSkillResult(d) {
  const sm = d.summary || {}, finds = asList(d.findings), auto = asList(d.auto_exec), notes = asList(d.notes), skipped = asList(d.skipped);
  const rank = x => SEV[x.severity] ?? 3;
  const byFile = new Map();
  finds.forEach(f => { if (!byFile.has(f.file)) byFile.set(f.file, []); byFile.get(f.file).push(f); });
  const files = [...byFile.entries()].map(([f, xs]) => [f, xs.sort((a, b) => rank(a) - rank(b) || (a.line || 0) - (b.line || 0))])
    .sort((a, b) => rank(a[1][0]) - rank(b[1][0]) || b[1].length - a[1].length);
  COPY.length = 0;
  const ci = COPY.push(skillSummaryText(d)) - 1;
  $('skResult').innerHTML = `
    <div class="sksum"><div><span class="mute">점검 대상</span> <b class="mono">${esc(d.source || '')}</b> <span class="mute">· 읽은 파일 ${esc(fmtInt(d.files_scanned))}개${skipped.length ? ` · 검사하지 못한 파일 ${esc(fmtInt(skipped.length))}개` : ''}</span></div>
      <button class="btn" data-copy="${ci}">결과 요약 복사</button></div>
    <div class="skcnt">${['high', 'mid', 'low'].map(k => `<div class="sv ${k}"><b>${esc(fmtInt(sm[k] || 0))}</b><span>위험 ${SEV_KO[k]}</span></div>`).join('')}</div>
    ${auto.length ? `<div class="skauto"><b>확인 없이 실행되는 것 ${auto.length}개</b><p class="mute">설치하면 사람이 승인하지 않아도 실행된다. 먼저 살펴본다.</p>
      ${auto.map(x => typeof x === 'string' ? `<div class="ska"><pre>${esc(x)}</pre></div>` : `<div class="ska"><div><span class="chip" title="${esc(x.kind || '')}">${esc(SKILL_KIND_KO[x.kind] || x.kind || '')}</span> ${esc(x.title_ko || '')} <span class="mute mono">${esc(x.file || '')}${x.line ? `:${esc(x.line)}` : ''}</span></div>${x.value ? `<pre>${esc(x.value)}</pre>` : ''}</div>`).join('')}</div>` : '<div class="note">확인 없이 실행되는 설정(allowed-tools·훅)은 찾지 못했다.</div>'}
    ${files.length ? `<div class="skscroll" title="목록 안에서 위아래로 스크롤">${files.map(([f, xs]) => `<div class="skfile"><div class="skfh"><b class="mono">${esc(f)}</b><span class="mute">${xs.length}건</span></div>
      ${xs.map(x => `<div class="skf ${esc(x.severity)}"><div class="skft"><span class="svb ${esc(x.severity)}">${esc(SEV_KO[x.severity] || x.severity)}</span>${x.line ? `<span class="mono mute">${esc(x.line)}번째 줄</span>` : ''}<b>${esc(x.title_ko)}</b>${x.kind ? `<span class="chip" title="${esc(x.kind)}">${esc(SKILL_KIND_KO[x.kind] || x.kind)}</span>` : ''}</div>
        ${x.why_ko ? `<p>${esc(x.why_ko)}</p>` : ''}${x.snippet ? `<pre>${esc(x.snippet)}</pre>` : ''}</div>`).join('')}</div>`).join('')}</div>` : '<div class="note">찾은 위험 요소가 없다.</div>'}
    ${skipped.length ? `<details class="note skskip"><summary><b>검사하지 못한 파일 ${esc(fmtInt(skipped.length))}개</b> · 위 결과에 이 파일들의 내용은 들어 있지 않다</summary><ul>${skipped.map(x => `<li><span class="mono">${esc(x.file)}</span> ${esc(x.reason)}${x.partial ? '(나머지는 검사함)' : ''}</li>`).join('')}</ul></details>` : ''}
    ${notes.length ? `<div class="sknotes"><b>검사 한계</b><ul>${notes.map(n => `<li>${esc(n)}</li>`).join('')}</ul></div>` : ''}`;
}
async function loadRecommend(token) {
  const p = new URLSearchParams();
  if (SK.category) p.set('category', SK.category);
  if (SK.q) p.set('q', SK.q);
  $('skList').innerHTML = loadingHtml();
  let d;
  try { d = await api(`/api/skills/recommend?${p}`); } catch (e) { if (token === gen && $('skList')) $('skList').innerHTML = errorHtml(e); return; }
  if (token !== gen || !$('skList')) return;
  const cats = asList(d.categories);
  $('skCats').innerHTML = `<button data-cat="" aria-pressed="${!SK.category}">전체</button>${cats.map(c => `<button data-cat="${esc(c.id)}" aria-pressed="${SK.category === c.id}" title="${esc(c.description_ko || '')}">${esc(c.name_ko)}</button>`).join('')}`;
  const items = asList(d.items).slice().sort((a, b) => (b.installs || 0) - (a.installs || 0));
  const src = asList(d.sources).map(x => (typeof x === 'string' ? x : x.name)).filter(Boolean);
  const day = d.collected_at ? String(d.collected_at).slice(0, 10) : '';
  const catName = id => (cats.find(c => c.id === id) || {}).name_ko || id;
  $('skList').innerHTML = (items.length ? items.map(x => `<div class="ski">
      <div class="skih">${extLink(x.source_url, x.name)}${x.kind ? `<span class="chip">${esc(x.kind === 'plugin' ? '플러그인' : x.kind === 'skill' ? '스킬' : x.kind)}</span>` : ''}${x.official ? '<span class="tag in">공식</span>' : ''}</div>
      <p>${esc(x.summary_ko || '')}</p>
      <div class="skim mute">설치 ${esc(fmtInt(x.installs))}${x.installs_source ? ` (${esc(x.installs_source)})` : ''}${x.stars != null ? ` · ★ ${esc(fmtInt(x.stars))}` : ''}${x.publisher ? ` · ${esc(x.publisher)}` : ''}${asList(x.categories).length ? ` · ${esc(asList(x.categories).map(catName).join(', '))}` : ''}</div>
      <div class="skia">${safeUrl(x.repo_url) ? `${extLink(x.repo_url, '저장소')}<button class="btn" data-check="${esc(x.repo_url)}">이 스킬 점검</button>` : ''}</div></div>`).join('')
    : `<div class="note">${esc(d.message || '조건에 맞는 추천이 없다.')}</div>`)
    + (src.length ? `<p class="mute skfoot">자료: ${esc(src[0])}${src.length > 1 ? ` 외 ${src.length - 1}곳` : ''}${day ? `, ${esc(day)} 기준` : ''} — 설치 수는 여러 에이전트 도구 합계</p>` : '');
}

/* ---------- 현황 ---------- */
ROUTES.overview = async (r, token) => {
  crumb(['현황']);
  view.innerHTML = `<div class="pad">${loadingHtml()}</div>`;
  const [ov, stats, llm, list] = await Promise.allSettled([api('/api/overview'), api('/api/stats/spans'), api('/api/metrics/llm'), api('/api/traces')]);
  if (token !== gen) return;
  const failed = [ov, stats, llm, list].filter(x => x.status === 'rejected');
  if (failed.length === 4) { view.innerHTML = `<div class="pad">${errorHtml(failed[0].reason)}</div>`; return; }
  const o = (ov.value && typeof ov.value === 'object' && !Array.isArray(ov.value)) ? ov.value : {};
  showActual(o.baseline);
  const traces = list.status === 'fulfilled' ? asList(list.value, 'traces', 'items') : [];
  const sp = stats.status === 'fulfilled' ? asList(stats.value, 'spans', 'items') : [];
  const pts = llm.status === 'fulfilled' ? asList(llm.value, 'points', 'items') : [];
  // /api/overview 에 값이 없으면 목록에서 계산한다
  const tot = traces.map(t => t.total_ms);
  const reqs = o.requests ?? traces.length;
  const p50 = o.p50_ms ?? quantile(tot, .5), p90 = o.p90_ms ?? quantile(tot, .9);
  const czr = o.cause_ratio ?? (traces.length ? traces.filter(t => (t.causes || []).length).length / traces.length : null);
  let rc = o.rule_counts;
  if (!rc) { rc = {}; traces.forEach(t => (t.causes || []).forEach(c => { rc[c] = (rc[c] || 0) + 1; })); }
  const rcs = Object.entries(rc).sort((a, b) => b[1] - a[1]);
  if (!reqs && !sp.length && !pts.length) { view.innerHTML = `<div class="pad">${await emptyHtml()}</div>`; return; }
  const rmax = Math.max(1, ...rcs.map(x => x[1]));
  const dp90 = o.p90_prev_ms != null && p90 != null ? p90 - o.p90_prev_ms : null;
  view.innerHTML = `<div class="pad">
    ${failed.length ? `<div class="note" style="margin-bottom:10px">일부 집계를 불러오지 못했다: ${esc(failed.map(f => f.reason && f.reason.message).join(', '))}</div>` : ''}
    <div class="kpis">
      <div class="kpi"><span>요청</span><b>${esc(fmtInt(reqs))}</b></div>
      <div class="kpi"><span>응답 p50</span><b>${esc(fmtMs(p50))}</b></div>
      <div class="kpi"><span>응답 p90</span><b>${esc(fmtMs(p90))}</b>${dp90 != null ? `<small>이전보다 ${dp90 >= 0 ? '+' : '−'}${esc(fmtMs(Math.abs(dp90)))}</small>` : ''}</div>
      <div class="kpi"><span>원인 걸린 요청</span><b>${esc(fmtPct(czr))}</b></div>
    </div>
    <div class="two">
      <div><b style="font-size:14px">원인 규칙별 발생 수</b><div style="margin-top:8px">${rcs.length ? rcs.map(([k, n]) => `<div class="hb"><span><span class="rid" title="규칙 ${esc(k)}">${esc(RULES[k] || k)}</span></span><span><i style="width:${((n / rmax) * 100).toFixed(1)}%"></i></span><span class="num">${esc(fmtInt(n))}</span></div>`).join('') : '<p class="mute">걸린 원인 없음</p>'}</div></div>
      <div class="scroll"><table class="stack"><thead><tr><th>구간</th><th class="num">건수</th><th class="num">p50</th><th class="num">p90</th><th class="num">오류율</th></tr></thead><tbody>
        ${sp.map(s => `<tr><td data-l="구간">${esc(s.name)} <span class="mute">${esc(svcLabel(s.service || ''))}</span></td><td data-l="건수" class="num">${esc(fmtInt(s.count))}</td><td data-l="p50" class="num">${esc(fmtMs(s.p50_ms))}</td><td data-l="p90" class="num">${esc(fmtMs(s.p90_ms))}</td><td data-l="오류율" class="num">${esc(fmtPct(s.error_ratio))}</td></tr>`).join('') || '<tr><td colspan="5" class="mute">구간 통계 없음</td></tr>'}
      </tbody></table></div>
    </div>
    <div class="vl" style="padding-inline:0;margin-top:16px">
      <div class="vlh"><b>모델 서버 처리 중·대기 ${metricBadge(pts)}</b><span class="mute"><i class="sw" style="background:var(--blue)"></i>처리 중 &nbsp;<i class="sw" style="background:var(--amber)"></i>대기</span></div>
      <div class="fig" id="ofig"></div>
    </div></div>`;
  const fig = $('ofig');
  onResize(fig, () => drawMetrics(fig, pts, null));
};

/* ---------- 평소 기준 컨트롤 ---------- */
const toLocalInput = us => { if (!us) return ''; const d = new Date(us / 1000); return `${d.getFullYear()}-${pad2(d.getMonth() + 1)}-${pad2(d.getDate())}T${pad2(d.getHours())}:${pad2(d.getMinutes())}`; };
let customOpen = false; // 「직접」 입력 칸이 열려 있는지. 유효한 기간이 들어오기 전까지는 이전 선택을 그대로 쓴다
// 줄에 보이는 버튼 글자. 비교 묶음은 짧은 이름으로 줄인다
const BL_SHORT = {route: '같은 경로', model: '같은 모델', file_ext: '같은 첨부 형식'};
function blSummary() {
  const per = BL.window !== 'custom' ? windowLabel(BL.window) : BL.from_us ? `${fmtShort(BL.from_us)} ~ ${fmtShort(BL.to_us)}` : '직접';
  const grp = BL.groups.length ? BL.groups.map(k => BL_SHORT[k]).join('+') : '같은 구간';
  return `평소: ${per} · ${grp} · ${fmtInt(BL.max)}건`;
}
function renderBaselineBar() {
  const custom = customOpen || BL.window === 'custom';
  $('blBtnText').textContent = blSummary();
  $('blWin').innerHTML = BL_WINDOWS.map(([v, l]) => `<button type="button" data-w="${v}" aria-pressed="${BL.window === v}">${esc(l)}</button>`).join('')
    + `<button type="button" data-w="custom" aria-pressed="${custom}">직접</button>`;
  $('blRange').hidden = !custom;
  if (BL.window === 'custom') { $('blFrom').value = toLocalInput(BL.from_us); $('blTo').value = toLocalInput(BL.to_us); }
  $('blMax').innerHTML = BL_MAX.map(v => `<button type="button" data-m="${v}" aria-pressed="${BL.max === v}">${esc(fmtInt(v))}</button>`).join('');
  $('blGroups').innerHTML = `<label><input type="checkbox" checked disabled> 같은 구간</label>`
    + BL_GROUPS.map(([k, l]) => `<label><input type="checkbox" data-g="${k}"${BL.groups.includes(k) ? ' checked' : ''}> ${esc(l)}</label>`).join('');
}
function applyBaseline() { renderBaselineBar(); saveBaseline(); if (blReady()) route(); }
$('blWin').addEventListener('click', e => {
  const b = e.target.closest('button[data-w]');
  if (!b) return;
  if (b.dataset.w === 'custom') {
    customOpen = true;
    renderBaselineBar(); $('blFrom').focus();
    return;
  }
  customOpen = false;
  $('blRangeMsg').textContent = '';
  Object.assign(BL, {window: +b.dataset.w, from_us: null, to_us: null});
  applyBaseline();
});
$('blRange').addEventListener('change', () => {
  const f = Date.parse($('blFrom').value), t = Date.parse($('blTo').value);
  const bad = !isNaN(f) && !isNaN(t) && t <= f;
  $('blRangeMsg').textContent = bad ? '끝이 시작보다 늦어야 합니다' : '';
  if (isNaN(f) || isNaN(t) || bad) return;
  Object.assign(BL, {window: 'custom', from_us: f * 1000, to_us: t * 1000});
  applyBaseline();
});
$('blMax').addEventListener('click', e => {
  const b = e.target.closest('button[data-m]');
  if (!b) return;
  BL.max = +b.dataset.m;
  applyBaseline();
});
$('blGroups').addEventListener('change', e => {
  const c = e.target.closest('input[data-g]');
  if (!c) return;
  BL.groups = BL_GROUPS.map(([k]) => k).filter(k => (k === c.dataset.g ? c.checked : BL.groups.includes(k)));
  applyBaseline();
});
// 버튼을 누르면 작은 창이 열린다. 바깥을 누르거나 Esc 로 닫는다. 값을 바꿔도 창은 열어 둔다(여러 개를 연달아 바꾸게)
function blOpen(on) {
  $('blPop').hidden = !on;
  $('blBtn').setAttribute('aria-expanded', on);
  if (on) ($('blPop').querySelector('#blWin button[aria-pressed=true]') || $('blPop').querySelector('button')).focus();
}
$('blBtn').addEventListener('click', () => blOpen($('blPop').hidden));
document.addEventListener('mousedown', e => { if (!$('blPop').hidden && !e.target.closest('.blwrap')) blOpen(false); });
document.addEventListener('keydown', e => { if (e.key === 'Escape' && !$('blPop').hidden) { blOpen(false); $('blBtn').focus(); } });
renderBaselineBar();

/* ---------- 시작 ---------- */
$('env').innerHTML = FIX ? '고정 데이터 모드<br><span class="fx">fixtures</span>' : '분석 API · 같은 주소<br>원문 저장은 데이터 보안 화면에서';
api('/api/errors').then(d => {
  const all = asList(d, 'groups', 'errors').filter(g => errHow(g) !== 'cancelled');
  if (all.length) $('navErr').textContent = `${all.length}종 · ${fmtInt(all.reduce((a, g) => a + (g.count || 0), 0))}건`;
}).catch(() => {});
if (!location.hash) history.replaceState(null, '', '#/traces');
route();
