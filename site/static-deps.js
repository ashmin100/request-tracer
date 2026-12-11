/* 정적 데모용 패키지 의존성 계산. static-api.js 가 /api/deps/* 에 답할 때 쓴다.
   주변 그래프를 패키지·단계마다 떠 두면 용량이 너무 커서, depmap 의 계산(depmap/depmap/app.py 의 graph·search)을 그대로 옮겼다.
   lock 은 build_site_demo.py 가 떠 둔 data/deps/graph/<프로젝트>.json: lock 파일의 모든 노드·간선(depmap 응답 모양 그대로).
   depmap 과 같은 결과인지는 scripts/check_site_deps.mjs 가 실제 API 와 비교해 확인한다. */
'use strict';
(() => {
  const canon = name => String(name).replace(/[-_.]+/g, '-').toLowerCase(); // packaging.utils.canonicalize_name

  // focus 가 없으면 리눅스 설치 대상 전체, 있으면 그 이름의 노드에서 간선 방향과 상관없이 depth(최대 3)단계까지. 없는 패키지면 null(실제는 404)
  function graph(lock, focus, depth) {
    let keep;
    if (focus == null) {
      keep = new Set(lock.nodes.filter(n => n.linux).map(n => n.id));
    } else {
      const want = canon(focus);
      const start = lock.nodes.filter(n => n.name === want).map(n => n.id);
      if (!start.length) return null;
      const near = new Map();
      for (const e of lock.edges) {
        for (const [a, b] of [[e.source, e.target], [e.target, e.source]]) {
          if (!near.has(a)) near.set(a, []);
          near.get(a).push(b);
        }
      }
      const max = Math.min(depth, 3);
      keep = new Set(start);
      const queue = start.map(id => [id, 0]);
      for (let i = 0; i < queue.length; i++) {
        const [id, d] = queue[i];
        if (d >= max) continue;
        for (const other of near.get(id) || []) {
          if (!keep.has(other)) { keep.add(other); queue.push([other, d + 1]); }
        }
      }
    }
    return {nodes: lock.nodes.filter(n => keep.has(n.id)), edges: lock.edges.filter(e => keep.has(e.source) && keep.has(e.target))};
  }

  // graphs: {프로젝트 id: lock}. 이름에 검색어가 든 패키지, 검색어로 시작하는 것 먼저·이름순 30개
  function search(graphs, q) {
    const want = String(q).trim() ? canon(String(q).trim()) : '';
    const hits = new Map();
    if (want) {
      for (const [pid, lock] of Object.entries(graphs)) {
        for (const n of lock.nodes) {
          if (!n.name.includes(want)) continue;
          if (!hits.has(n.name)) hits.set(n.name, {name: n.name, projects: [], severity: 0});
          const h = hits.get(n.name);
          h.projects.push(pid);
          h.severity = Math.max(h.severity, n.severity || 0);
        }
      }
    }
    const rank = h => (h.name.startsWith(want) ? 0 : 1);
    return [...hits.values()].sort((a, b) => rank(a) - rank(b) || (a.name < b.name ? -1 : a.name > b.name ? 1 : 0)).slice(0, 30);
  }

  globalThis.demoDeps = {canon, graph, search};
})();
