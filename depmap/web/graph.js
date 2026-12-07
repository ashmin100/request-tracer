/* 의존성 그래프 그리기. 약속은 web/CONTRACT.md 의 「graph.js 가 내놓는 것」.
   캔버스 2D + d3-force 배치 + d3-zoom 이동·확대 + d3-drag 점 끌기. 전역 d3 를 쓴다. */
(function () {
  'use strict';

  const R_MIN = 3, R_MAX = 14, R_ROOT = 18;   // 확대 1 기준 반지름(px)
  const FADE_MS = 140;                        // 흐려지고 밝아지는 시간 상수
  const HOVER_DIM = 0.12, HIGHLIGHT_DIM = 0.3;
  const LABEL_K0 = 0.75, LABEL_K1 = 1.4;      // 이 확대 사이에서 이름표가 서서히 나타난다
  const VERSION_K = 1.8, ARROW_K = 1.5;
  const FONT_PX = 12, VER_PX = 10;
  const VIEW_MS = 650;
  const SCALE_EXTENT = [0.05, 8];

  const reduceMotion = () => !!(window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches);
  const clamp = (v, a, b) => (v < a ? a : v > b ? b : v);

  function readColors() {
    const cs = getComputedStyle(document.documentElement);
    const v = (name, fb) => cs.getPropertyValue(name).trim() || fb;
    return {
      sev: [0, 1, 2, 3, 4].map(i => v('--sev-' + i, '#888')),
      new: v('--new', '#13C9BA'), line: v('--line', '#404854'), accent: v('--accent', '#4C90F0'),
      root: v('--kind-root', '#F6F7F9'), direct: v('--kind-direct', '#8ABBFF'),
      fg0: v('--fg-0', '#fff'), fg1: v('--fg-1', '#ddd'), mute: v('--fg-mute', '#888'), bg0: v('--bg-0', '#111'),
      font: v('--font-ui', 'sans-serif'),
    };
  }

  function create(container, opts) {
    opts = opts || {};
    const canvas = document.createElement('canvas');
    canvas.setAttribute('role', 'img');
    canvas.setAttribute('aria-label', '패키지 의존성 그래프');
    canvas.style.cssText = 'position:absolute;left:0;top:0;display:block;';
    const restorePosition = getComputedStyle(container).position === 'static';
    if (restorePosition) container.style.position = 'relative';
    container.appendChild(canvas);
    const ctx = canvas.getContext('2d');
    const sel = d3.select(canvas);

    let colors = readColors();
    let width = 0, height = 0, dpr = 1;
    let transform = d3.zoomIdentity;
    let byId = new Map();
    let nodes = [], edges = [], visNodes = [], visEdges = [];
    let isVisible = () => true;
    let hoverNode = null, hoverSet = null, selectedId = null, highlight = null;
    let dragging = null, dragMoved = false;
    let qt = null, raf = 0, lastFrame = 0, needFit = false, destroyed = false;
    const textWidth = new Map();

    // ---------- 배치 계산 ----------
    const link = d3.forceLink().distance(l => 20 + l.source.r + l.target.r);
    const sim = d3.forceSimulation()
      .velocityDecay(0.4)
      .force('link', link)
      .force('charge', d3.forceManyBody().strength(n => -30 - n.r * 4).distanceMax(500))
      .force('x', d3.forceX(0).strength(0.05))
      .force('y', d3.forceY(0).strength(0.05))
      .force('collide', d3.forceCollide(n => n.r + 3).iterations(1))
      .on('tick', () => { qt = null; requestDraw(); })
      .stop();

    // ---------- 이동·확대, 끌기 ----------
    const zoom = d3.zoom().scaleExtent(SCALE_EXTENT).clickDistance(4)
      .on('zoom', ev => { transform = ev.transform; requestDraw(); });

    const drag = d3.drag().container(canvas).clickDistance(4)
      .subject(ev => {
        const n = nodeAt(ev.x, ev.y);
        // 끌기 좌표는 화면 기준으로 주고 받는다. 점 좌표로 바꾸는 건 drag 처리에서.
        return n ? { n, x: transform.applyX(n.x), y: transform.applyY(n.y) } : null;
      })
      .on('start', ev => {
        const n = ev.subject.n;
        dragging = n; dragMoved = false;
        n.fx = n.x; n.fy = n.y;
        setHover(n);
      })
      .on('drag', ev => {
        const n = ev.subject.n;
        if (!dragMoved) { dragMoved = true; sim.alphaTarget(0.3).restart(); }
        n.fx = transform.invertX(ev.x); n.fy = transform.invertY(ev.y);
      })
      .on('end', ev => {
        const n = ev.subject.n;
        n.fx = null; n.fy = null;
        if (dragMoved) sim.alphaTarget(0);
        dragging = null;
      });

    // drag 를 먼저 건다: 점 위에서 누르면 drag 가 이벤트를 멈춰 zoom 의 이동이 시작되지 않는다.
    sel.call(drag).call(zoom);

    const zoomDblclick = sel.on('dblclick.zoom');
    sel.on('dblclick.zoom', function (ev) {
      const n = nodeAtEvent(ev);
      if (n) { ev.preventDefault(); if (opts.onExpand) opts.onExpand(n.id); return; }
      if (zoomDblclick) zoomDblclick.apply(this, arguments);
    });

    sel.on('click.depgraph', ev => {
      const n = nodeAtEvent(ev);
      selectedId = n ? n.id : null;
      requestDraw();
      if (opts.onSelect) opts.onSelect(selectedId);
    });
    sel.on('pointermove.depgraph', ev => {
      if (dragging || ev.buttons) return;
      const n = nodeAtEvent(ev);
      canvas.style.cursor = n ? 'pointer' : '';
      setHover(n);
    });
    sel.on('pointerleave.depgraph', () => { if (!dragging) { canvas.style.cursor = ''; setHover(null); } });

    function nodeAtEvent(ev) { const p = d3.pointer(ev, canvas); return nodeAt(p[0], p[1]); }

    function nodeAt(sx, sy) {
      if (!visNodes.length) return null;
      if (!qt) qt = d3.quadtree(visNodes, d => d.x, d => d.y);
      const x = transform.invertX(sx), y = transform.invertY(sy), slack = 3 / transform.k;
      const n = qt.find(x, y, R_ROOT + slack);
      if (!n) return null;
      const dx = n.x - x, dy = n.y - y, r = drawRadius(n) + slack;
      return dx * dx + dy * dy <= r * r ? n : null;
    }

    function setHover(n) {
      if (n === hoverNode) return;
      hoverNode = n;
      hoverSet = n ? new Set(n.nb) : null;
      requestDraw();
      if (opts.onHover) opts.onHover(n ? n.id : null);
    }

    // ---------- 데이터 ----------
    function setData(data) {
      const old = byId;
      const fresh = !data.nodes.some(d => old.has(d.id));
      byId = new Map();
      for (const d of data.nodes) {
        let n = old.get(d.id);
        if (!n) n = { id: d.id, fade: 1, nb: [] };
        n.data = d;
        n.sev = clamp(d.severity | 0, 0, 4);
        n.deg = 0;
        byId.set(d.id, n);
      }
      nodes = Array.from(byId.values());
      edges = [];
      for (const e of data.edges) {
        const s = byId.get(e.source), t = byId.get(e.target);
        if (!s || !t) continue;
        edges.push({ source: s, target: t, data: e, fade: 1 });
        s.deg++; t.deg++;
      }
      const maxDeg = Math.max(1, ...nodes.filter(n => n.data.kind !== 'root').map(n => n.deg));
      for (const n of nodes) {
        n.r = n.data.kind === 'root' ? R_ROOT : R_MIN + (R_MAX - R_MIN) * Math.sqrt(n.deg / maxDeg);
      }
      textWidth.clear();
      if (hoverNode && byId.get(hoverNode.id) !== hoverNode) setHover(null);
      rebuildVisible();
      if (fresh) {
        // 처음 보는 묶음은 미리 돌려 거의 자리 잡은 상태에서 보여 주고 화면에 맞춘다.
        sim.alpha(1);
        const ticks = reduceMotion() ? 300 : 200;
        for (let i = 0; i < ticks; i++) sim.tick();
        qt = null;
        if (width && height) sel.call(zoom.transform, fitTransform()); else needFit = true;
        if (!reduceMotion()) sim.restart();
        requestDraw();
      } else {
        sim.alpha(Math.max(sim.alpha(), 0.3)).restart();
      }
    }

    function rebuildVisible() {
      visNodes = [];
      for (const n of nodes) { n.vis = !!isVisible(n.data); n.nb = []; if (n.vis) visNodes.push(n); }
      visEdges = edges.filter(e => e.source.vis && e.target.vis);
      for (const e of visEdges) { e.source.nb.push(e.target); e.target.nb.push(e.source); }
      placeNew();
      sim.nodes(visNodes);
      link.links(visEdges);
      qt = null;
      if (hoverNode && !hoverNode.vis) setHover(null);
      else if (hoverNode) hoverSet = new Set(hoverNode.nb);
    }

    // 자리가 없는 점을 이미 자리 잡은 이웃 곁에 둔다. 자리 잡은 점이 하나도 없으면 d3 기본 배치에 맡긴다.
    function placeNew() {
      const placed = visNodes.filter(n => n.x != null && !isNaN(n.x));
      if (!placed.length) return;
      let todo = visNodes.filter(n => n.x == null || isNaN(n.x));
      while (todo.length) {
        const rest = [];
        for (const n of todo) {
          const p = n.nb.find(m => m.x != null && !isNaN(m.x));
          if (!p) { rest.push(n); continue; }
          const a = Math.random() * 2 * Math.PI, d = p.r + n.r + 10 + Math.random() * 10;
          n.x = p.x + Math.cos(a) * d; n.y = p.y + Math.sin(a) * d; n.vx = n.vy = 0;
        }
        if (rest.length === todo.length) break;
        todo = rest;
      }
      if (!todo.length) return;
      let sx = 0, sy = 0;
      for (const n of placed) { sx += n.x; sy += n.y; }
      for (const n of todo) {
        const a = Math.random() * 2 * Math.PI, d = 30 + Math.random() * 60;
        n.x = sx / placed.length + Math.cos(a) * d; n.y = sy / placed.length + Math.sin(a) * d; n.vx = n.vy = 0;
      }
    }

    // ---------- 화면 이동 ----------
    function fitTransform() {
      if (!visNodes.length || !width || !height) return transform;
      let x0 = Infinity, y0 = Infinity, x1 = -Infinity, y1 = -Infinity;
      for (const n of visNodes) {
        x0 = Math.min(x0, n.x - n.r); x1 = Math.max(x1, n.x + n.r);
        y0 = Math.min(y0, n.y - n.r); y1 = Math.max(y1, n.y + n.r);
      }
      const pad = 40;
      const k = clamp(Math.min((width - 2 * pad) / Math.max(1, x1 - x0), (height - 2 * pad) / Math.max(1, y1 - y0)),
        SCALE_EXTENT[0], 2);
      return d3.zoomIdentity.translate(width / 2 - k * (x0 + x1) / 2, height / 2 - k * (y0 + y1) / 2).scale(k);
    }

    // 이름 없는 전환을 쓴다: d3-zoom 은 사용자가 끌거나 휠을 돌리면 이름 없는 전환만 끊는다.
    function animateTo(t) {
      if (reduceMotion() || !width) { sel.call(zoom.transform, t); return; }
      sel.transition().duration(VIEW_MS).ease(d3.easeCubicInOut).call(zoom.transform, t);
    }

    function fit() { if (width && height) animateTo(fitTransform()); else needFit = true; }

    function select(id) {
      selectedId = id == null ? null : id;
      requestDraw();
      const n = selectedId == null ? null : byId.get(selectedId);
      if (!n || !n.vis || n.x == null || !width) return;
      const k = transform.k;
      animateTo(d3.zoomIdentity.translate(width / 2 - k * n.x, height / 2 - k * n.y).scale(k));
    }

    function resize() {
      if (destroyed) return;
      const w = container.clientWidth, h = container.clientHeight, r = window.devicePixelRatio || 1;
      if (w === width && h === height && r === dpr) return;
      const hadSize = width > 0 && height > 0, dw = w - width, dh = h - height;
      width = w; height = h; dpr = r;
      canvas.width = Math.max(1, Math.round(w * r)); canvas.height = Math.max(1, Math.round(h * r));
      canvas.style.width = w + 'px'; canvas.style.height = h + 'px';
      colors = readColors();
      textWidth.clear();
      if (!w || !h) return;
      if (needFit) { needFit = false; sel.call(zoom.transform, fitTransform()); }
      else if (hadSize && (dw || dh)) {
        // 크기가 바뀌어도 보던 가운데를 유지한다.
        sel.call(zoom.transform, d3.zoomIdentity.translate(transform.x + dw / 2, transform.y + dh / 2).scale(transform.k));
      }
      requestDraw();
    }

    // ---------- 그리기 ----------
    function requestDraw() { if (!raf && !destroyed) raf = requestAnimationFrame(frame); }

    function nodeTarget(n) {
      if (hoverNode) return n === hoverNode || hoverSet.has(n) ? 1 : HOVER_DIM;
      if (highlight) return highlight.has(n.id) || n.id === selectedId ? 1 : HIGHLIGHT_DIM;
      return 1;
    }
    function edgeTarget(e) {
      if (hoverNode) return e.source === hoverNode || e.target === hoverNode ? 1 : HOVER_DIM / 2;
      return Math.min(nodeTarget(e.source), nodeTarget(e.target));
    }

    function frame(now) {
      raf = 0;
      const dt = lastFrame ? Math.min(100, now - lastFrame) : 16;
      lastFrame = now;
      const a = reduceMotion() ? 1 : 1 - Math.exp(-dt / FADE_MS);
      let animating = false;
      const step = (o, t) => {
        if (Math.abs(t - o.fade) < 0.004) o.fade = t;
        else { o.fade += (t - o.fade) * a; animating = true; }
      };
      for (const n of visNodes) step(n, nodeTarget(n));
      for (const e of visEdges) step(e, edgeTarget(e));
      draw();
      if (animating) requestDraw(); else lastFrame = 0;
    }

    function drawRadius(n) { return Math.max(n.r, 1.5 / transform.k); }

    function isForcedLabel(n) {
      return n === hoverNode || n.id === selectedId || (highlight && highlight.has(n.id)) ||
        n.data.kind === 'root' || n.sev >= 3;
    }

    function measure(text, px) {
      const key = px + '|' + text;
      let w = textWidth.get(key);
      if (w == null) { ctx.font = px + 'px ' + colors.font; w = ctx.measureText(text).width; textWidth.set(key, w); }
      return w;
    }

    function draw() {
      ctx.setTransform(1, 0, 0, 1, 0, 0);
      ctx.clearRect(0, 0, canvas.width, canvas.height);
      if (!width || !height) return;
      const k = transform.k;
      const vx0 = transform.invertX(-40), vx1 = transform.invertX(width + 40);
      const vy0 = transform.invertY(-40), vy1 = transform.invertY(height + 40);
      const onScreen = n => n.x >= vx0 - n.r && n.x <= vx1 + n.r && n.y >= vy0 - n.r && n.y <= vy1 + n.r;
      ctx.setTransform(dpr * k, 0, 0, dpr * k, dpr * transform.x, dpr * transform.y);

      // 선
      ctx.lineWidth = 1 / k;
      const arrows = k >= ARROW_K, aw = 3 / k;   // 화살촉 반폭 3px, 길이 약 7px(화면 기준)
      for (const e of visEdges) {
        const s = e.source, t = e.target;
        if ((s.x < vx0 && t.x < vx0) || (s.x > vx1 && t.x > vx1) || (s.y < vy0 && t.y < vy0) || (s.y > vy1 && t.y > vy1)) continue;
        const linux = e.data.linux !== false;
        const lit = hoverNode && (s === hoverNode || t === hoverNode);
        ctx.globalAlpha = e.fade * (linux ? 0.9 : 0.45);
        ctx.strokeStyle = ctx.fillStyle = lit ? colors.mute : colors.line;
        ctx.setLineDash(linux ? [] : [4 / k, 3 / k]);
        ctx.beginPath(); ctx.moveTo(s.x, s.y); ctx.lineTo(t.x, t.y); ctx.stroke();
        if (arrows) {
          const dx = t.x - s.x, dy = t.y - s.y, len = Math.hypot(dx, dy);
          const back = drawRadius(t) + (t.data.new ? 5 : 1.5) / k;
          if (len > back + aw * 2) {
            const ux = dx / len, uy = dy / len, tx = t.x - ux * back, ty = t.y - uy * back;
            ctx.beginPath();
            ctx.moveTo(tx, ty);
            ctx.lineTo(tx - ux * aw * 2.2 - uy * aw, ty - uy * aw * 2.2 + ux * aw);
            ctx.lineTo(tx - ux * aw * 2.2 + uy * aw, ty - uy * aw * 2.2 - ux * aw);
            ctx.closePath(); ctx.fill();
          }
        }
      }
      ctx.setLineDash([]);

      // 강조 후광
      if (highlight) {
        ctx.fillStyle = colors.accent;
        for (const n of visNodes) {
          if (!highlight.has(n.id) || !onScreen(n)) continue;
          ctx.globalAlpha = 0.3 * n.fade;
          ctx.beginPath(); ctx.arc(n.x, n.y, drawRadius(n) + 6 / k, 0, 2 * Math.PI); ctx.fill();
          ctx.globalAlpha = 0.9 * n.fade;
          ctx.strokeStyle = colors.accent; ctx.lineWidth = 1.5 / k; ctx.stroke();
        }
      }

      // 점
      for (const n of visNodes) {
        if (!onScreen(n)) continue;
        const d = n.data, r = drawRadius(n), linux = d.linux !== false;
        ctx.globalAlpha = n.fade * (d.dev ? 0.45 : 1) * (linux ? 1 : 0.4);
        ctx.fillStyle = d.kind === 'root' ? colors.root : colors.sev[n.sev];
        ctx.beginPath(); ctx.arc(n.x, n.y, r, 0, 2 * Math.PI); ctx.fill();
        if (!linux) {
          ctx.strokeStyle = colors.mute; ctx.lineWidth = 1 / k; ctx.setLineDash([2 / k, 2 / k]);
          ctx.stroke(); ctx.setLineDash([]);
        } else if (d.kind === 'direct') {
          ctx.strokeStyle = colors.direct; ctx.lineWidth = Math.min(1.2 / k, r * 0.4); ctx.stroke();
        }
        let ring = r;
        if (d.new) {
          ring = r + 3 / k;
          ctx.globalAlpha = n.fade;
          ctx.strokeStyle = colors.new; ctx.lineWidth = 1.5 / k;
          ctx.beginPath(); ctx.arc(n.x, n.y, ring, 0, 2 * Math.PI); ctx.stroke();
        }
        if (n.id === selectedId) {
          ctx.globalAlpha = 1;
          ctx.strokeStyle = colors.fg0; ctx.lineWidth = 2 / k;
          ctx.beginPath(); ctx.arc(n.x, n.y, ring + 4 / k, 0, 2 * Math.PI); ctx.stroke();
        }
      }

      // 이름표(화면 좌표). 우선순위 순서로 아래·위·오른쪽·왼쪽 자리를 차례로 보고, 빈 자리가 없으면 그리지 않는다.
      // 가리킨 점과 선택한 점은 가장 먼저 놓으므로 늘 보인다. 나머지는 확대하면 자리가 생겨 나타난다.
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
      const zoomAlpha = clamp((k - LABEL_K0) / (LABEL_K1 - LABEL_K0), 0, 1);
      const showVer = k >= VERSION_K;
      const cand = [];
      for (const n of visNodes) {
        if (!onScreen(n)) continue;
        const forced = isForcedLabel(n);
        if (!forced && zoomAlpha === 0) continue;
        const focus = n === hoverNode || n.id === selectedId;
        cand.push({ n, forced, focus });
      }
      cand.sort((a, b) => (b.focus - a.focus) || (b.forced - a.forced) || b.n.r - a.n.r);
      const placed = [];
      const free = box => !placed.some(p => box[0] < p[2] && box[2] > p[0] && box[1] < p[3] && box[3] > p[1]);
      ctx.textBaseline = 'top';
      ctx.lineJoin = 'round';
      for (const c of cand) {
        const n = c.n, d = n.data;
        const alpha = (c.forced ? 1 : zoomAlpha) * n.fade;
        if (alpha < 0.03) continue;
        const wName = measure(d.name, FONT_PX);
        const ver = showVer && d.version ? d.version : '';
        const wVer = ver ? measure(ver, VER_PX) + 4 : 0;
        const w = wName + wVer, hgt = FONT_PX + 2;
        const sx = transform.applyX(n.x), sy = transform.applyY(n.y);
        const gap = drawRadius(n) * k + (d.new ? 6 : 3);
        const spots = [
          [sx - w / 2, sy + gap],                 // 아래
          [sx - w / 2, sy - gap - hgt],           // 위
          [sx + gap + 2, sy - hgt / 2],           // 오른쪽
          [sx - gap - 2 - w, sy - hgt / 2],       // 왼쪽
        ];
        let at = null;
        for (const [x, y] of spots) {
          const box = [x - 2, y, x + w + 2, y + hgt];
          if (free(box)) { at = [x, y]; placed.push(box); break; }
        }
        if (!at) continue;
        const [x, top] = at;
        ctx.globalAlpha = alpha;
        ctx.font = FONT_PX + 'px ' + colors.font;
        ctx.textAlign = 'left';
        ctx.strokeStyle = colors.bg0; ctx.lineWidth = 3;
        ctx.strokeText(d.name, x, top);
        ctx.fillStyle = c.focus ? colors.fg0 : colors.fg1;
        ctx.fillText(d.name, x, top);
        if (ver) {
          ctx.font = VER_PX + 'px ' + colors.font;
          ctx.strokeText(ver, x + wName + 4, top + 1.5);
          ctx.fillStyle = colors.mute;
          ctx.fillText(ver, x + wName + 4, top + 1.5);
        }
      }
      ctx.globalAlpha = 1;
    }

    // ---------- 내놓는 것 ----------
    const ro = typeof ResizeObserver === 'function' ? new ResizeObserver(() => resize()) : null;
    if (ro) ro.observe(container);
    resize();

    return {
      setData,
      setVisible(fn) {
        isVisible = typeof fn === 'function' ? fn : () => true;
        rebuildVisible();
        sim.alpha(Math.max(sim.alpha(), 0.3)).restart();
        requestDraw();
      },
      setHighlight(set) {
        highlight = set && set.size ? set : null;
        requestDraw();
      },
      select,
      fit,
      resize,
      destroy() {
        if (destroyed) return;
        destroyed = true;
        sim.stop(); sim.on('tick', null);
        if (raf) cancelAnimationFrame(raf);
        if (ro) ro.disconnect();
        sel.interrupt();
        sel.on('.zoom', null).on('.drag', null).on('.depgraph', null);
        canvas.remove();
        if (restorePosition) container.style.position = '';
      },
    };
  }

  window.DepGraph = { create };
})();
