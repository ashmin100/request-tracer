#!/usr/bin/env node
/* 정적 데모의 패키지 의존성 응답이 실제 depmap 과 같은지 확인한다.
   site/static-deps.js 의 계산(주변 그래프·전체 그래프·검색)과 site/data/deps/ 의 떠 둔 파일을
   실제 depmap API 응답과 하나씩 비교한다. 노드·간선은 순서 없이(간선은 개수까지) 비교하고, 검색은 순서까지 비교한다.

     node scripts/check_site_deps.mjs [--depmap http://127.0.0.1:8110] [--site site]

   다른 결과가 있으면 처음 몇 개를 보여 주고 1 로 끝난다. */
import fs from 'node:fs';
import path from 'node:path';
import vm from 'node:vm';

const arg = (k, d) => { const i = process.argv.indexOf(k); return i > 0 ? process.argv[i + 1] : d; };
const BASE = arg('--depmap', 'http://127.0.0.1:8110').replace(/\/$/, '');
const SITE = arg('--site', path.join(path.dirname(new URL(import.meta.url).pathname), '..', 'site'));
const DATA = path.join(SITE, 'data', 'deps');

const ctx = {};
vm.createContext(ctx);
vm.runInContext(fs.readFileSync(path.join(SITE, 'static-deps.js'), 'utf8'), ctx);
const D = ctx.demoDeps;
if (!D) throw new Error('static-deps.js 가 demoDeps 를 내놓지 않는다');

const readJson = f => JSON.parse(fs.readFileSync(path.join(DATA, f), 'utf8'));
async function real(p) {
  const r = await fetch(`${BASE}/api/${p}`);
  return {status: r.status, body: r.status === 200 ? await r.json() : null};
}
const key = v => JSON.stringify(v, Object.keys(v).sort());
const bag = list => list.map(key).sort().join('\n');
const fails = [];
const fail = (what, detail) => { fails.push(`${what}: ${detail}`); };
function sameGraph(what, mine, theirs) {
  if (bag(mine.nodes) !== bag(theirs.nodes)) fail(what, `노드 ${mine.nodes.length}개 / 실제 ${theirs.nodes.length}개`);
  if (bag(mine.edges) !== bag(theirs.edges)) fail(what, `간선 ${mine.edges.length}개 / 실제 ${theirs.edges.length}개`);
}

const overview = (await real('overview')).body;
const graphs = {};
let checked = 0;
for (const {id} of overview.projects) {
  const lock = readJson(`graph/${encodeURIComponent(id)}.json`);
  graphs[id] = lock;
  sameGraph(`${id} 전체 그래프`, D.graph(lock, null, 1), (await real(`graph/${encodeURIComponent(id)}`)).body);
  const names = [...new Set(lock.nodes.map(n => n.name))].sort();
  for (const name of names) {
    for (const depth of [1, 2, 3]) {
      const r = await real(`graph/${encodeURIComponent(id)}?focus=${encodeURIComponent(name)}&depth=${depth}`);
      sameGraph(`${id} ${name} ${depth}단계`, D.graph(lock, name, depth), r.body);
      checked++;
    }
  }
  // 대소문자·구분자가 다른 이름과 없는 이름
  const odd = names[0].toUpperCase().replace(/-/g, '_');
  sameGraph(`${id} ${odd} 1단계`, D.graph(lock, odd, 1), (await real(`graph/${encodeURIComponent(id)}?focus=${encodeURIComponent(odd)}&depth=1`)).body);
  if (D.graph(lock, 'no-such-package-x', 1) !== null) fail(`${id} 없는 패키지`, '실제는 404 인데 null 이 아니다');
  for (const f of ['findings', 'overview', 'status']) {
    const mine = f === 'findings' ? readJson(`findings/${encodeURIComponent(id)}.json`) : readJson(`${f}.json`);
    const theirs = (await real(f === 'findings' ? `findings/${encodeURIComponent(id)}` : f)).body;
    if (JSON.stringify(mine) !== JSON.stringify(theirs)) fail(`${id} ${f}`, '떠 둔 파일이 실제 응답과 다르다');
  }
}

const allNames = [...new Set(Object.values(graphs).flatMap(g => g.nodes.map(n => n.name)))].sort();
const queries = new Set(['', ' ', 'LANG', 'lang_chain', 'py', 'zzz-none', 'Open.AI']);
for (const n of allNames) { queries.add(n); queries.add(n.slice(0, 2)); queries.add(n.slice(1, 4)); }
for (const q of queries) {
  const theirs = (await real(`search?q=${encodeURIComponent(q)}`)).body;
  const mine = D.search(graphs, q);
  if (JSON.stringify(mine) !== JSON.stringify(theirs)) fail(`검색 ${JSON.stringify(q)}`, `${mine.length}건 / 실제 ${theirs.length}건`);
}

for (const n of allNames) {
  const theirs = await real(`package/${encodeURIComponent(n)}`);
  const file = path.join(DATA, 'package', `${n}.json`);
  const mine = fs.existsSync(file) ? JSON.parse(fs.readFileSync(file, 'utf8')) : null;
  if (theirs.status === 200 ? JSON.stringify(mine) !== JSON.stringify(theirs.body) : mine !== null) fail(`패키지 ${n}`, '떠 둔 파일이 실제 응답과 다르다');
}

console.log(`프로젝트 ${overview.projects.length}개 · 주변 그래프 ${checked}개 · 검색 ${queries.size}개 · 패키지 ${allNames.length}개 비교`);
if (fails.length) {
  console.log(`다름 ${fails.length}건`);
  for (const f of fails.slice(0, 15)) console.log(`  ${f}`);
  process.exit(1);
}
console.log('모두 같음');
