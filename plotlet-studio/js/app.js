// Plotlet Studio – Hauptanwendung
PL.hooks = PL.hooks || {};
(function () {
  const geo = PL.geo, imp = PL.importers, tp = PL.toolpath, conn = PL.connection;
  const $ = id => document.getElementById(id);
  const sleep = ms => new Promise(r => setTimeout(r, ms));

  /* ================================================================ Einstellungen */

  const SCHEMA = [
    { group: 'Arbeitsbereich' },
    { key: 'workW', label: 'Breite', unit: 'Schritte', def: 1600, min: 100, step: 10, hint: 'Standard: 1600 (Postkarte 6×4″)' },
    { key: 'workH', label: 'Höhe', unit: 'Schritte', def: 1000, min: 100, step: 10, hint: 'Standard: 1000' },
    { key: 'margin', label: 'Sicherheitsrand', unit: 'Schritte', def: 40, min: 0, step: 5 },
    { key: 'stepsPerMm', label: 'Schritte pro mm', def: 10.5, min: 0.1, step: 0.1, hint: 'Mit dem Kalibrier-Muster nachmessen' },
    { key: 'penWidth', label: 'Stiftbreite (Vorschau)', unit: 'mm', def: 0.5, min: 0.05, step: 0.05 },
    { group: 'Stift (Servo)' },
    { key: 'penUp', label: 'Winkel oben', unit: '°', def: 90, min: 0, max: 180, step: 1 },
    { key: 'penDown', label: 'Winkel unten', unit: '°', def: 26, min: 0, max: 180, step: 1, hint: 'Kleiner = fester andrücken' },
    { key: 'zDelay', label: 'Dauer Stiftbewegung', unit: 'ms', def: 200, min: 0, step: 50, hint: 'PEN_DELAY in der Firmware' },
    { group: 'Mechanik' },
    { key: 'invertX', label: 'X-Richtung umkehren', type: 'bool', def: false },
    { key: 'invertY', label: 'Y-Richtung umkehren', type: 'bool', def: false },
    { key: 'yScale', label: 'Y-Faktor', def: 1, min: 0.05, step: 0.01, hint: '0.66 beim GT2-Riemen-Umbau' },
    { key: 'msPerStep', label: 'Zeit pro Schritt', unit: 'ms', def: 12.5, min: 0.1, step: 0.5, hint: 'Für die Zeitschätzung: 4 × STEP_DELAY + 0,5' },
    { key: 'simultaneous', label: 'X und Y gleichzeitig', type: 'bool', def: true, hint: 'Firmware fährt Schrägen mit beiden Achsen zugleich' },
    { key: 'maxSegment', label: 'Max. Bewegung je Befehl', unit: 'Schritte', def: 500, min: 50, step: 50 },
    { group: 'Optimierung' },
    { key: 'optimize', label: 'Reihenfolge optimieren', type: 'bool', def: true, hint: 'Kürzere Leerfahrten, Linien werden ggf. umgedreht' },
    { key: 'simplify', label: 'Vereinfachen', unit: 'Schritte', def: 0.6, min: 0, step: 0.1, hint: '0 = aus' },
    { key: 'joinTol', label: 'Lücken schließen bis', unit: 'Schritte', def: 3, min: 0, step: 1, hint: 'Stift bleibt bei kleinen Lücken unten' },
    { key: 'clipToArea', label: 'Auf sicheren Bereich zuschneiden', type: 'bool', def: true },
    { key: 'returnHome', label: 'Am Ende zum Nullpunkt', type: 'bool', def: true },
    { group: 'Verbindung' },
    { key: 'baud', label: 'Baudrate', def: 115200, min: 300, step: 1 },
    { key: 'resetDelay', label: 'Wartezeit nach Verbinden', unit: 'ms', def: 2000, min: 0, step: 100, hint: 'Arduino Nano startet beim Verbinden neu' },
    { key: 'cmdOverhead', label: 'Overhead je Befehl', unit: 'ms', def: 10, min: 0, step: 1, hint: 'Bluetooth: eher 60 ms' },
    { key: 'timeoutExtra', label: 'Zusätzliche Timeout-Reserve', unit: 'ms', def: 5000, min: 500, step: 500 },
    { key: 'simSpeed', label: 'Simulator-Tempo', unit: '×', def: 20, min: 1, step: 1 },
    { key: 'namePrefix', label: 'BLE-Gerätename', type: 'text', def: 'BLEPLOTTER' },
    { key: 'serviceUUID', label: 'BLE-Service-UUID', type: 'text', def: '5817e2d6-642e-4523-8098-259279a002f2' },
    { key: 'characteristicUUID', label: 'BLE-Characteristic-UUID', type: 'text', def: '5ed7832a-308b-427b-b99c-77a56e362349' }
  ];
  const DEFAULTS = {};
  SCHEMA.forEach(f => { if (f.key) DEFAULTS[f.key] = f.def; });

  const store = {
    get(k, d) { try { const v = localStorage.getItem(k); return v == null ? d : JSON.parse(v); } catch (e) { return d; } },
    set(k, v) { try { localStorage.setItem(k, JSON.stringify(v)); return true; } catch (e) { return false; } }
  };

  const S = Object.assign({}, DEFAULTS, store.get('plotlet.settings', {}));
  // Alte Standardwerte (150/90) aus früheren Versionen auf die neuen umstellen
  if (S.penUp === 150 && S.penDown === 90) { S.penUp = DEFAULTS.penUp; S.penDown = DEFAULTS.penDown; store.set('plotlet.settings', S); }

  /* ================================================================ Zustand */

  const state = {
    objects: [],
    sel: null,
    result: null,          // { polys, cmds, stats }
    dirty: true,
    undo: [], redo: [],
    pos: { x: 0, y: 0, pen: 'up' },
    link: null, connecting: false,
    job: null,
    view: { zoom: 0.5, ox: 0, oy: 0 },
    jogStep: 100,
    done: { path: null, idx: 0 }
  };
  let nextId = 1;

  const mm = steps => steps / S.stepsPerMm;
  const fmtMm = (steps, d = 1) => (steps / S.stepsPerMm).toFixed(d).replace('.', ',');
  const fmtNum = (v, d = 1) => Number(v).toFixed(d).replace('.', ',');
  const fmtTime = ms => {
    if (!isFinite(ms)) return '–';
    let s = Math.max(0, Math.round(ms / 1000));
    const h = Math.floor(s / 3600); s -= h * 3600;
    const m = Math.floor(s / 60); s -= m * 60;
    return h ? `${h} h ${m} min` : m ? `${m} min ${s} s` : `${s} s`;
  };
  const safeRect = () => ({ x0: -S.workW / 2 + S.margin, x1: S.workW / 2 - S.margin, y0: S.margin, y1: S.workH - S.margin });

  /* ================================================================ Objekte */

  function makeObject(polys, kind, name, source, frame) {
    const b = frame || geo.bbox(polys);
    const local = polys.map(p => p.map(([x, y]) => [x - b.x, y - b.y]));
    return {
      id: nextId++, name, kind, source: source || null,
      polys: local, w: Math.max(b.w, 1e-6), h: Math.max(b.h, 1e-6),
      cx: 0, cy: S.workH / 2, scale: 1, rot: 0, fx: 1, fy: 1
    };
  }

  function setPolys(o, polys, frame) {
    const b = frame || geo.bbox(polys);
    o.polys = polys.map(p => p.map(([x, y]) => [x - b.x, y - b.y]));
    o.w = Math.max(b.w, 1e-6); o.h = Math.max(b.h, 1e-6);
    o._path = null;
  }

  function objMat(o) {
    const r = o.rot * Math.PI / 180, c = Math.cos(r), s = Math.sin(r);
    return { a: o.scale * c * o.fx, b: o.scale * s * o.fx, c: -o.scale * s * o.fy, d: o.scale * c * o.fy };
  }
  function objXf(o) {
    const m = objMat(o), hw = o.w / 2, hh = o.h / 2;
    return ([x, y]) => [o.cx + m.a * (x - hw) + m.c * (y - hh), o.cy + m.b * (x - hw) + m.d * (y - hh)];
  }
  function objToLocal(o, X, Y) {
    const m = objMat(o), det = m.a * m.d - m.b * m.c || 1e-12;
    const dx = X - o.cx, dy = Y - o.cy;
    return [(m.d * dx - m.c * dy) / det + o.w / 2, (-m.b * dx + m.a * dy) / det + o.h / 2];
  }
  function objCorners(o) {
    const f = objXf(o);
    return [f([0, 0]), f([o.w, 0]), f([o.w, o.h]), f([0, o.h])];
  }
  function objWorldBox(o) { return geo.bbox([objCorners(o)]); }
  function objPath(o) {
    if (o._path) return o._path;
    const p = new Path2D();
    for (const pl of o.polys) {
      if (!pl.length) continue;
      p.moveTo(pl[0][0], pl[0][1]);
      if (pl.length === 1) p.lineTo(pl[0][0] + 0.01, pl[0][1]);
      for (let k = 1; k < pl.length; k++) p.lineTo(pl[k][0], pl[k][1]);
    }
    return (o._path = p);
  }

  function rotatedSize(o, scale) {
    const r = o.rot * Math.PI / 180, c = Math.abs(Math.cos(r)), s = Math.abs(Math.sin(r));
    return [(o.w * c + o.h * s) * scale, (o.w * s + o.h * c) * scale];
  }
  function fitObject(o, shrinkOnly) {
    const r = safeRect(), aw = r.x1 - r.x0, ah = r.y1 - r.y0;
    const [bw, bh] = rotatedSize(o, 1);
    const sc = Math.min(aw / bw, ah / bh);
    if (!shrinkOnly || o.scale > sc) o.scale = sc;
    centerObject(o);
  }
  function centerObject(o) {
    const r = safeRect();
    o.cx = (r.x0 + r.x1) / 2; o.cy = (r.y0 + r.y1) / 2;
  }
  function isOutside(o) {
    const b = objWorldBox(o), r = safeRect(), e = 0.5;
    return b.x < r.x0 - e || b.y < r.y0 - e || b.x + b.w > r.x1 + e || b.y + b.h > r.y1 + e;
  }

  function snapshot() { return { objects: state.objects.map(o => Object.assign({}, o)), sel: state.sel }; }
  function pushUndo() {
    state.undo.push(snapshot());
    if (state.undo.length > 80) state.undo.shift();
    state.redo.length = 0;
  }
  function restore(snap) {
    state.objects = snap.objects.map(o => Object.assign({}, o));
    state.sel = state.objects.some(o => o.id === snap.sel) ? snap.sel : null;
    changed(true);
  }
  function undo() { if (!state.undo.length || jobActive()) return; state.redo.push(snapshot()); restore(state.undo.pop()); }
  function redo() { if (!state.redo.length || jobActive()) return; state.undo.push(snapshot()); restore(state.redo.pop()); }

  function addObject(o, opts) {
    opts = opts || {};
    pushUndo();
    if (opts.fit) fitObject(o, opts.shrinkOnly);
    else if (opts.center !== false) centerObject(o);
    state.objects.push(o);
    state.sel = o.id;
    changed(true);
    if (!opts.keepTab) showTab('obj');
  }
  const selected = () => state.objects.find(o => o.id === state.sel) || null;

  /* ================================================================ Berechnung */

  let computeTimer = null;
  function changed(structural) {
    state.dirty = true;
    clearTimeout(computeTimer);
    computeTimer = setTimeout(computeNow, 120);
    if (structural) renderObjectPanel();
    else updatePropValues();
    saveProjectSoon();
    requestDraw();
  }

  function planObjects(objects) {
    let polys = [];
    // Die Endpunkte bleiben auch beim Umkehren eines Strichs erhalten.
    const liftEnds = new WeakSet();
    for (const o of objects) {
      if (o.hidden) continue;
      const transform = objXf(o);
      let paths = o.polys.filter(p => p.length).map(p => geo.dedupe(p.map(transform), 0.25));
      if (S.clipToArea) paths = geo.clipRect(paths, safeRect());
      for (let p of paths) {
        if (S.simplify > 0) p = geo.simplify(p, S.simplify);
        if (o.source && o.source.penLift) {
          liftEnds.add(p[0]);
          liftEnds.add(p[p.length - 1]);
        }
        polys.push(p);
      }
    }
    const travelBefore = geo.travelLength(polys, [0, 0]);
    if (S.optimize) polys = geo.optimizeOrder(polys, [0, 0]);
    polys = geo.joinPolys(polys, S.joinTol, liftEnds);
    const cmds = tp.build(polys, S, liftEnds);
    const stats = tp.stats(cmds);
    stats.travelBefore = travelBefore;
    stats.polys = polys.length;
    stats.bbox = geo.bbox(polys);
    return { polys, cmds, stats };
  }

  function computeNow() {
    clearTimeout(computeTimer);
    if (jobActive()) return;
    const { polys, cmds, stats } = planObjects(state.objects);
    // Pfad für Leerfahrten
    const travel = new Path2D();
    let px = 0, py = 0;
    for (const c of cmds) {
      if (c.t === 'l') {
        if (c.pen === 'up') { travel.moveTo(px, py); travel.lineTo(c.x, c.y); }
        px = c.x; py = c.y;
      }
    }
    state.result = { polys, cmds, stats, travel };
    state.dirty = false;
    resetDone();
    // Ein abgeschlossener oder gestoppter Auftrag passt nicht mehr zur geänderten Zeichnung
    if (state.job && !state.job.running) { state.job = null; $('btnResume').hidden = true; }
    renderStats();
    updateJobUI();
    requestDraw();
  }
  function ensureResult() { if (state.dirty || !state.result) computeNow(); return state.result; }

  /* ================================================================ Zeichenfläche */

  const canvas = $('canvas'), ctx = canvas.getContext('2d'), wrap = $('canvasWrap');
  let colors = {};
  function readColors() {
    const cs = getComputedStyle(document.documentElement);
    for (const k of ['stage', 'paper', 'ink', 'travel', 'grid', 'accent', 'danger', 'muted', 'border', 'ok', 'warn', 'surface', 'text'])
      colors[k] = cs.getPropertyValue('--' + k).trim();
  }

  let drawQueued = false;
  function requestDraw() { if (!drawQueued) { drawQueued = true; requestAnimationFrame(draw); } }

  function resize() {
    const dpr = window.devicePixelRatio || 1;
    const w = wrap.clientWidth, h = wrap.clientHeight;
    canvas.width = Math.max(1, Math.round(w * dpr));
    canvas.height = Math.max(1, Math.round(h * dpr));
    requestDraw();
  }
  function fitView() {
    const w = wrap.clientWidth, h = wrap.clientHeight;
    state.view.zoom = baseZoom();
    state.view.user = false;
    state.view.ox = w / 2;
    state.view.oy = (h - S.workH * state.view.zoom) / 2;
    requestDraw();
  }
  const toScreen = (x, y) => [x * state.view.zoom + state.view.ox, y * state.view.zoom + state.view.oy];
  const toWorld = (sx, sy) => [(sx - state.view.ox) / state.view.zoom, (sy - state.view.oy) / state.view.zoom];

  function draw() {
    drawQueued = false;
    const dpr = window.devicePixelRatio || 1, z = state.view.zoom;
    const W = S.workW, H = S.workH;
    ctx.setTransform(1, 0, 0, 1, 0, 0);
    ctx.fillStyle = colors.stage;
    ctx.fillRect(0, 0, canvas.width, canvas.height);
    const world = () => ctx.setTransform(dpr * z, 0, 0, dpr * z, dpr * state.view.ox, dpr * state.view.oy);
    world();
    const px = v => v / z;   // CSS-Pixel in Welt-Einheiten

    // Papier
    ctx.save();
    ctx.shadowColor = 'rgba(0,0,0,.18)'; ctx.shadowBlur = 18 * dpr; ctx.shadowOffsetY = 4 * dpr;
    ctx.fillStyle = colors.paper;
    ctx.fillRect(-W / 2, 0, W, H);
    ctx.restore();

    // Raster (10 mm)
    if ($('showGrid').checked) {
      const g = 10 * S.stepsPerMm;
      if (g * z > 6) {
        ctx.beginPath();
        for (let x = 0; x <= W / 2; x += g) { ctx.moveTo(x, 0); ctx.lineTo(x, H); if (x) { ctx.moveTo(-x, 0); ctx.lineTo(-x, H); } }
        for (let y = 0; y <= H; y += g) { ctx.moveTo(-W / 2, y); ctx.lineTo(W / 2, y); }
        ctx.strokeStyle = colors.grid; ctx.lineWidth = px(1); ctx.stroke();
      }
    }
    // Sicherer Bereich
    const r = safeRect();
    ctx.setLineDash([px(5), px(4)]);
    ctx.strokeStyle = 'rgba(120,130,150,.6)'; ctx.lineWidth = px(1);
    ctx.strokeRect(r.x0, r.y0, r.x1 - r.x0, r.y1 - r.y0);
    ctx.setLineDash([]);
    ctx.strokeStyle = 'rgba(120,130,150,.35)';
    ctx.strokeRect(-W / 2, 0, W, H);

    // Objekte
    const penPx = Math.max(1, S.penWidth * S.stepsPerMm * z);
    const progress = state.done.idx > 0;
    for (const o of state.objects) {
      if (o.hidden) continue;
      const m = objMat(o), f = objXf(o), o0 = f([0, 0]);
      const strokeObj = (color, alpha) => {
        ctx.save();
        ctx.transform(m.a, m.b, m.c, m.d, o0[0], o0[1]);
        ctx.globalAlpha = alpha;
        ctx.strokeStyle = color;
        ctx.lineWidth = penPx / (z * o.scale);
        ctx.lineCap = 'round'; ctx.lineJoin = 'round';
        ctx.stroke(objPath(o));
        ctx.restore();
      };
      if ((o.kind === 'image' || o.kind === 'ki') && o.source && o.source.showRef && o.source.dataURL) {
        if (!o._imgEl) { o._imgEl = new Image(); o._imgEl.onload = requestDraw; o._imgEl.src = o.source.dataURL; }
        if (o._imgEl.complete && o._imgEl.naturalWidth) {
          ctx.save();
          ctx.transform(m.a, m.b, m.c, m.d, o0[0], o0[1]);
          ctx.globalAlpha = 0.35;
          ctx.drawImage(o._imgEl, 0, 0, o.w, o.h);
          ctx.restore();
        }
      }
      const out = isOutside(o);
      if (out && S.clipToArea) strokeObj(colors.danger, 0.35);
      ctx.save();
      if (S.clipToArea) { ctx.beginPath(); ctx.rect(r.x0, r.y0, r.x1 - r.x0, r.y1 - r.y0); ctx.clip(); }
      strokeObj(colors.ink, progress ? 0.25 : 1);
      ctx.restore();
    }

    const res = state.result && !state.dirty ? state.result : null;
    // Leerfahrten
    if (res && $('showTravel').checked) {
      ctx.setLineDash([px(3), px(4)]);
      ctx.strokeStyle = colors.travel; ctx.globalAlpha = 0.7; ctx.lineWidth = px(1);
      ctx.stroke(res.travel);
      ctx.setLineDash([]); ctx.globalAlpha = 1;
    }
    // Reihenfolge (Farbverlauf)
    if (res && $('showOrder').checked && res.polys.length <= 6000) {
      const n = res.polys.length;
      ctx.lineWidth = px(2); ctx.lineCap = 'round';
      res.polys.forEach((p, i) => {
        ctx.strokeStyle = `hsl(${(i / Math.max(1, n - 1)) * 280}, 85%, 50%)`;
        ctx.beginPath(); ctx.moveTo(p[0][0], p[0][1]);
        for (let k = 1; k < p.length; k++) ctx.lineTo(p[k][0], p[k][1]);
        ctx.stroke();
      });
    }
    // Fortschritt
    if (state.done.path) {
      ctx.strokeStyle = colors.accent; ctx.lineWidth = penPx / z; ctx.lineCap = 'round'; ctx.lineJoin = 'round';
      ctx.stroke(state.done.path);
    }
    if (PL.hooks.drawOverlay) { ctx.save(); try { PL.hooks.drawOverlay(ctx, px); } catch (e) { console.error(e); } ctx.restore(); }

    // Nullpunkt
    ctx.strokeStyle = colors.accent; ctx.lineWidth = px(1.5);
    ctx.beginPath(); ctx.moveTo(px(-10), 0); ctx.lineTo(px(10), 0); ctx.moveTo(0, 0); ctx.lineTo(0, px(10)); ctx.stroke();

    // Auswahl
    const o = selected();
    if (o && !jobActive()) {
      const cs = objCorners(o);
      ctx.strokeStyle = colors.accent; ctx.lineWidth = px(1.2);
      ctx.setLineDash([px(4), px(3)]);
      ctx.beginPath(); cs.forEach((c, i) => i ? ctx.lineTo(c[0], c[1]) : ctx.moveTo(c[0], c[1])); ctx.closePath(); ctx.stroke();
      ctx.setLineDash([]);
      const rh = rotHandle(o);
      const topMid = objXf(o)([o.w / 2, 0]);
      ctx.beginPath(); ctx.moveTo(topMid[0], topMid[1]); ctx.lineTo(rh[0], rh[1]); ctx.stroke();
      ctx.fillStyle = colors.paper;
      for (const c of cs) { ctx.beginPath(); ctx.rect(c[0] - px(4.5), c[1] - px(4.5), px(9), px(9)); ctx.fill(); ctx.stroke(); }
      ctx.beginPath(); ctx.arc(rh[0], rh[1], px(5.5), 0, Math.PI * 2); ctx.fill(); ctx.stroke();
    }

    // Stiftposition
    if (state.link || state.job) {
      const { x, y, pen } = state.pos;
      ctx.beginPath(); ctx.arc(x, y, px(7), 0, Math.PI * 2);
      ctx.fillStyle = pen === 'down' ? colors.accent : 'rgba(255,255,255,.85)';
      ctx.strokeStyle = colors.accent; ctx.lineWidth = px(2);
      ctx.fill(); ctx.stroke();
      ctx.beginPath(); ctx.arc(x, y, px(1.8), 0, Math.PI * 2); ctx.fillStyle = pen === 'down' ? '#fff' : colors.accent; ctx.fill();
    }

    // Beschriftung (in Bildschirm-Koordinaten)
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    ctx.font = '11px system-ui, sans-serif';
    ctx.fillStyle = colors.muted;
    const [ox, oy] = toScreen(0, 0);
    ctx.fillText('Start', ox + 8, oy - 6);
    const [ax, ay] = toScreen(W / 2, H);
    ctx.textAlign = 'right';
    ctx.fillText(`${fmtMm(W, 0)} × ${fmtMm(H, 0)} mm`, ax, ay + 16);
    ctx.textAlign = 'left';

    $('zoomLabel').textContent = Math.round(z / baseZoom() * 100) + '%';
    $('emptyHint').style.display = state.objects.length ? 'none' : '';
  }
  function baseZoom() {
    const w = wrap.clientWidth, h = wrap.clientHeight;
    return Math.max(0.02, Math.min((w - 80) / S.workW, (h - 80) / S.workH));
  }
  function rotHandle(o) {
    const f = objXf(o), top = f([o.w / 2, 0]), m = objMat(o);
    let ux = -m.c, uy = -m.d;
    const l = Math.hypot(ux, uy) || 1;
    const d = 26 / state.view.zoom;
    return [top[0] + ux / l * d, top[1] + uy / l * d];
  }

  // ---------- Interaktion
  let drag = null;
  canvas.addEventListener('pointerdown', e => {
    canvas.setPointerCapture(e.pointerId);
    const rect = canvas.getBoundingClientRect();
    const sx = e.clientX - rect.left, sy = e.clientY - rect.top;
    const [wx, wy] = toWorld(sx, sy);
    const locked = jobActive();
    if (e.button === 1 || e.button === 2 || spaceDown || locked) {
      drag = { mode: 'pan', sx, sy, ox: state.view.ox, oy: state.view.oy, moved: false };
      return;
    }
    const o = selected();
    const near = (p, rad) => { const [qx, qy] = toScreen(p[0], p[1]); return Math.hypot(qx - sx, qy - sy) <= rad; };
    if (o) {
      if (near(rotHandle(o), 9)) { drag = { mode: 'rot', o, snap: snapshot(), a0: Math.atan2(wy - o.cy, wx - o.cx), rot0: o.rot }; return; }
      if (objCorners(o).some(c => near(c, 9))) { drag = { mode: 'scale', o, snap: snapshot(), d0: Math.hypot(wx - o.cx, wy - o.cy) || 1, s0: o.scale }; return; }
    }
    // Treffer-Test, oberstes Objekt zuerst
    const pad = 6 / state.view.zoom;
    for (let i = state.objects.length - 1; i >= 0; i--) {
      const ob = state.objects[i];
      if (ob.hidden) continue;
      const [lx, ly] = objToLocal(ob, wx, wy), p = pad / ob.scale;
      if (lx >= -p && ly >= -p && lx <= ob.w + p && ly <= ob.h + p) {
        if (state.sel !== ob.id) { state.sel = ob.id; renderObjectPanel(); }
        drag = { mode: 'move', o: ob, snap: snapshot(), wx, wy, cx: ob.cx, cy: ob.cy };
        requestDraw();
        return;
      }
    }
    drag = { mode: 'pan', sx, sy, ox: state.view.ox, oy: state.view.oy, moved: false, deselect: true };
  });
  canvas.addEventListener('pointermove', e => {
    const rect = canvas.getBoundingClientRect();
    const sx = e.clientX - rect.left, sy = e.clientY - rect.top;
    const [wx, wy] = toWorld(sx, sy);
    $('hud').textContent = `X ${fmtMm(wx)}  Y ${fmtMm(wy)} mm   ·   ${Math.round(wx)}, ${Math.round(wy)} Schritte`;
    if (!drag) { updateCursor(sx, sy); return; }
    if (drag.mode === 'pan') {
      if (Math.hypot(sx - drag.sx, sy - drag.sy) > 3) drag.moved = true;
      state.view.ox = drag.ox + sx - drag.sx; state.view.oy = drag.oy + sy - drag.sy;
      if (drag.moved) state.view.user = true;
      requestDraw(); return;
    }
    const o = drag.o;
    drag.changed = true;
    if (drag.mode === 'move') {
      o.cx = drag.cx + wx - drag.wx; o.cy = drag.cy + wy - drag.wy;
      if (e.shiftKey) { const g = S.stepsPerMm * 5; o.cx = Math.round(o.cx / g) * g; o.cy = Math.round(o.cy / g) * g; }
    } else if (drag.mode === 'scale') {
      o.scale = Math.max(1e-4, drag.s0 * Math.hypot(wx - o.cx, wy - o.cy) / drag.d0);
    } else if (drag.mode === 'rot') {
      let r = drag.rot0 + (Math.atan2(wy - o.cy, wx - o.cx) - drag.a0) * 180 / Math.PI;
      if (e.shiftKey) r = Math.round(r / 15) * 15;
      o.rot = ((r % 360) + 540) % 360 - 180;
    }
    state.dirty = true;
    updatePropValues();
    requestDraw();
  });
  const endDrag = () => {
    if (!drag) return;
    if (drag.mode === 'pan' && drag.deselect && !drag.moved && state.sel) { state.sel = null; renderObjectPanel(); requestDraw(); }
    if (drag.changed) {
      state.undo.push(drag.snap); state.redo.length = 0;
      changed(false); renderObjectList();
    }
    drag = null;
  };
  canvas.addEventListener('pointerup', endDrag);
  canvas.addEventListener('pointercancel', endDrag);
  canvas.addEventListener('contextmenu', e => e.preventDefault());
  canvas.addEventListener('wheel', e => {
    e.preventDefault();
    const rect = canvas.getBoundingClientRect();
    const sx = e.clientX - rect.left, sy = e.clientY - rect.top;
    zoomAt(sx, sy, Math.exp(-e.deltaY * 0.0015));
  }, { passive: false });
  function zoomAt(sx, sy, f) {
    const [wx, wy] = toWorld(sx, sy);
    const b = baseZoom();
    state.view.zoom = Math.min(b * 40, Math.max(b * 0.2, state.view.zoom * f));
    state.view.ox = sx - wx * state.view.zoom; state.view.oy = sy - wy * state.view.zoom;
    state.view.user = true;
    requestDraw();
  }
  function updateCursor(sx, sy) {
    const o = selected();
    let cur = 'default';
    if (jobActive()) cur = 'grab';
    else if (o) {
      const near = (p, rad) => { const [qx, qy] = toScreen(p[0], p[1]); return Math.hypot(qx - sx, qy - sy) <= rad; };
      if (near(rotHandle(o), 9)) cur = 'alias';
      else if (objCorners(o).some(c => near(c, 9))) cur = 'nwse-resize';
    }
    if (cur === 'default') {
      const [wx, wy] = toWorld(sx, sy);
      if (state.objects.some(ob => { const [lx, ly] = objToLocal(ob, wx, wy); return lx >= 0 && ly >= 0 && lx <= ob.w && ly <= ob.h; })) cur = 'move';
    }
    canvas.style.cursor = spaceDown ? 'grab' : cur;
  }
  let spaceDown = false;

  /* ================================================================ Panels */

  function showTab(name) {
    document.querySelectorAll('.tab').forEach(t => t.classList.toggle('active', t.dataset.tab === name));
    document.querySelectorAll('.tabpane').forEach(p => p.classList.toggle('active', p.dataset.pane === name));
  }
  document.querySelectorAll('.tab').forEach(t => t.addEventListener('click', () => showTab(t.dataset.tab)));

  const KIND = { svg: 'SVG', hlr: 'HLR', json: 'JSON', text: 'Text', image: 'Bild', pattern: 'Muster', ki: 'KI' };
  function renderObjectList() {
    const el = $('objList');
    if (!state.objects.length) { el.innerHTML = ''; return; }
    el.innerHTML = state.objects.slice().reverse().map(o => `
      <div class="obj ${o.id === state.sel ? 'sel' : ''}" data-id="${o.id}">
        <span class="badge">${KIND[o.kind] || o.kind}</span>
        <span class="nm" title="${esc(o.name)}">${esc(o.name)}</span>
        ${isOutside(o) ? '<span class="warn" title="Ragt über den sicheren Bereich hinaus">außerhalb</span>' : ''}
      </div>`).join('');
    el.querySelectorAll('.obj').forEach(d => d.addEventListener('click', () => { state.sel = +d.dataset.id; renderObjectPanel(); requestDraw(); }));
  }
  const esc = s => String(s).replace(/[&<>"]/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));

  function renderObjectPanel() {
    renderObjectList();
    const el = $('objProps'), o = selected();
    if (!o) {
      el.innerHTML = `<div class="empty-props">${state.objects.length ? 'Klicke ein Objekt auf der Karte an, um es zu bearbeiten.' : 'Noch keine Objekte – füge im Reiter „Hinzufügen“ etwas hinzu.'}</div>`;
      return;
    }
    const src = o.source || {};
    let extra = '';
    if (o.kind === 'text') {
      extra = `<h4>Text</h4>
        <textarea data-src="text" rows="3">${esc(src.text || '')}</textarea>
        <div class="row2"><label>Ausrichtung<select data-src="align">
          ${['left', 'center', 'right'].map(a => `<option value="${a}" ${src.align === a ? 'selected' : ''}>${{ left: 'Links', center: 'Mitte', right: 'Rechts' }[a]}</option>`).join('')}
        </select></label><label>Zeilenabstand<input type="number" step="0.1" min="0.8" data-src="lineHeight" value="${src.lineHeight || 1.6}"></label></div>
        <label>Schrifthöhe (mm)<input type="number" step="0.5" min="0.5" data-prop="fontsize"></label>`;
    } else if (o.kind === 'image') {
      const mode = src.mode || 'hatch';
      const slider = (key, label, min, max, step, def) => {
        const v = src[key] != null ? src[key] : def;
        return `<label>${label}: <span data-out="${key}">${v}</span><input type="range" min="${min}" max="${max}" step="${step}" data-src="${key}" value="${v}"></label>`;
      };
      extra = `<h4>Bild-Stil</h4>
        <label>Stil<select data-src="mode">${Object.entries(imp.IMAGE_MODES).map(([k, l]) => `<option value="${k}" ${k === mode ? 'selected' : ''}>${l}</option>`).join('')}</select></label>
        ${mode === 'contour' || mode === 'mix' ? slider('detail', 'Detail der Konturen', 0, 1, 0.05, 0.5) + slider('smooth', 'Glättung', 0.5, 4, 0.1, 1.5) : ''}
        ${mode !== 'contour' ? slider('lines', mode === 'spiral' ? 'Dichte (Windungen ×2)' : 'Linien über die lange Seite', 20, 250, 1, 90) : ''}
        ${mode === 'hatch' || mode === 'mix' ? slider('levels', 'Tonstufen', 1, 4, 1, 3) : ''}
        ${mode === 'squiggle' || mode === 'spiral' ? slider('amp', 'Ausschlag', 0.3, 1.6, 0.05, 1) : ''}
        <h4>Bildkorrektur</h4>
        ${slider('contrast', 'Kontrast', 0.3, 3, 0.05, 1)}
        ${slider('gamma', 'Helligkeit (Gamma)', 0.3, 3, 0.05, 1)}
        <label class="check"><input type="checkbox" data-src="mask" ${src.mask ? 'checked' : ''}> Ovale Portrait-Maske (Ränder ausblenden)</label>
        <label class="check"><input type="checkbox" data-src="invert" ${src.invert ? 'checked' : ''}> Invertieren</label>
        <label class="check"><input type="checkbox" data-src="showRef" ${src.showRef ? 'checked' : ''}> Foto als Vorlage einblenden</label>`;
    } else if (o.kind === 'ki') {
      extra = `<h4>KI</h4><p class="hint">${esc(src.info || '')}</p>
        ${src.dataURL ? `<label class="check"><input type="checkbox" data-src="showRef" ${src.showRef ? 'checked' : ''}> Kamerabild als Vorlage einblenden</label>` : ''}`;
    } else if (o.kind === 'pattern' && imp.PATTERNS[src.name] && imp.PATTERNS[src.name].max) {
      const P = imp.PATTERNS[src.name];
      extra = `<h4>Muster</h4><label>${P.param}<input type="number" data-src="n" min="${P.min}" max="${P.max}" value="${src.n}"></label>`;
    }
    const pts = o.polys.reduce((s, p) => s + p.length, 0);
    el.innerHTML = `
      <h4>Objekt</h4>
      <label>Name<input type="text" data-prop="name" value="${esc(o.name)}"></label>
      <div class="row2">
        <label>Breite (mm)<input type="number" step="0.5" min="0.1" data-prop="width"></label>
        <label>Höhe (mm)<input type="number" step="0.5" min="0.1" data-prop="height"></label>
      </div>
      <div class="row3">
        <label>X (mm)<input type="number" step="0.5" data-prop="x"></label>
        <label>Y (mm)<input type="number" step="0.5" data-prop="y"></label>
        <label>Drehung (°)<input type="number" step="1" data-prop="rot"></label>
      </div>
      <div class="btnrow">
        <button class="btn sm" data-act="rotl" title="90° nach links">⟲ 90°</button>
        <button class="btn sm" data-act="rotr" title="90° nach rechts">⟳ 90°</button>
        <button class="btn sm" data-act="flipx" title="Horizontal spiegeln">⇋</button>
        <button class="btn sm" data-act="flipy" title="Vertikal spiegeln">⇵</button>
        <button class="btn sm" data-act="fit">Einpassen</button>
        <button class="btn sm" data-act="center">Zentrieren</button>
      </div>
      <div class="btnrow">
        <button class="btn sm" data-act="up" title="Weiter nach vorne (später zeichnen)">↑ Vorne</button>
        <button class="btn sm" data-act="down" title="Weiter nach hinten">↓ Hinten</button>
        <button class="btn sm" data-act="dup">Duplizieren</button>
        <button class="btn sm danger" data-act="del">Löschen</button>
      </div>
      ${extra}
      <p class="hint">${o.polys.length.toLocaleString('de')} Linien · ${pts.toLocaleString('de')} Punkte</p>`;
    updatePropValues(true);

    el.querySelectorAll('[data-prop]').forEach(inp => inp.addEventListener('change', () => {
      const v = inp.type === 'number' ? parseFloat(inp.value) : inp.value;
      if (inp.type === 'number' && !isFinite(v)) return;
      pushUndo();
      const p = inp.dataset.prop;
      if (p === 'name') o.name = v || o.name;
      if (p === 'width') { const [bw] = rotatedSize(o, 1); o.scale = Math.max(1e-4, v * S.stepsPerMm / bw); }
      if (p === 'height') { const [, bh] = rotatedSize(o, 1); o.scale = Math.max(1e-4, v * S.stepsPerMm / bh); }
      if (p === 'x') o.cx = v * S.stepsPerMm;
      if (p === 'y') o.cy = v * S.stepsPerMm;
      if (p === 'rot') o.rot = v;
      if (p === 'fontsize') o.scale = v * S.stepsPerMm / 21;
      changed(false); renderObjectList();
    }));
    el.querySelectorAll('[data-act]').forEach(b => b.addEventListener('click', () => objAction(o, b.dataset.act)));
    el.querySelectorAll('[data-src]').forEach(inp => {
      const ev = inp.type === 'range' ? 'input' : 'change';
      inp.addEventListener(ev, () => {
        const out = el.querySelector(`[data-out="${inp.dataset.src}"]`);
        if (out) out.textContent = inp.value;
        regenSoon(o, inp);
      });
    });
  }

  function updatePropValues(force) {
    const el = $('objProps'), o = selected();
    if (!o) return;
    const [bw, bh] = rotatedSize(o, o.scale);
    const vals = { width: mm(bw).toFixed(1), height: mm(bh).toFixed(1), x: mm(o.cx).toFixed(1), y: mm(o.cy).toFixed(1), rot: Math.round(o.rot * 10) / 10, fontsize: mm(o.scale * 21).toFixed(1) };
    el.querySelectorAll('[data-prop]').forEach(inp => {
      const k = inp.dataset.prop;
      if (k in vals && (force || document.activeElement !== inp)) inp.value = vals[k];
    });
  }

  let regenTimer = null;
  function regenSoon(o, inp) {
    const k = inp.dataset.src;
    const v = inp.type === 'checkbox' ? inp.checked : inp.type === 'range' || inp.type === 'number' ? parseFloat(inp.value) : inp.value;
    if (k === 'showRef') { o.source = Object.assign({}, o.source, { showRef: v }); saveProjectSoon(); requestDraw(); return; }
    clearTimeout(regenTimer);
    regenTimer = setTimeout(async () => {
      pushUndo();
      o.source = Object.assign({}, o.source, { [k]: v });
      await regenerate(o);
      changed(false);
      if (k === 'mode') { renderObjectPanel(); return; }
      const hint = $('objProps').querySelector('p.hint');
      if (hint) hint.textContent = `${o.polys.length.toLocaleString('de')} Linien · ${o.polys.reduce((s, p) => s + p.length, 0).toLocaleString('de')} Punkte`;
    }, inp.type === 'range' ? 180 : 60);
  }

  async function regenerate(o) {
    const src = o.source;
    if (o.kind === 'text') {
      setPolys(o, imp.textToPolys(src.text || ' ', { align: src.align, lineHeight: src.lineHeight }));
    } else if (o.kind === 'image') {
      if (!o._gray) o._gray = await imp.loadImageGray(src.dataURL, 800);
      const g = o._gray;
      setPolys(o, imp.renderImage(g, src), { x: 0, y: 0, w: g.w, h: g.h });
    } else if (o.kind === 'pattern') {
      const oldW = o.w * o.scale;
      setPolys(o, imp.makePattern(src.name, src.n, S.stepsPerMm));
      if (src.name !== 'kalibrierung') o.scale = oldW / o.w;
    }
  }

  function objAction(o, act) {
    if (jobActive()) return;
    const i = state.objects.indexOf(o);
    pushUndo();
    switch (act) {
      case 'rotl': o.rot = ((o.rot - 90 + 540) % 360) - 180; break;
      case 'rotr': o.rot = ((o.rot + 90 + 540) % 360) - 180; break;
      case 'flipx': o.fx *= -1; break;
      case 'flipy': o.fy *= -1; break;
      case 'fit': fitObject(o); break;
      case 'center': centerObject(o); break;
      case 'up': if (i < state.objects.length - 1) state.objects.splice(i + 1, 0, state.objects.splice(i, 1)[0]); break;
      case 'down': if (i > 0) state.objects.splice(i - 1, 0, state.objects.splice(i, 1)[0]); break;
      case 'dup': {
        const c = Object.assign({}, o, { id: nextId++, name: o.name + ' (Kopie)', source: o.source ? Object.assign({}, o.source) : null });
        c.cx += 10 * S.stepsPerMm; c.cy += 10 * S.stepsPerMm;
        state.objects.splice(i + 1, 0, c); state.sel = c.id; break;
      }
      case 'del': state.objects.splice(i, 1); state.sel = null; break;
    }
    changed(true);
  }

  function renderSettings() {
    const el = $('settingsForm');
    el.innerHTML = SCHEMA.map(f => {
      if (f.group) return `<h4>${f.group}</h4>`;
      const hint = f.hint ? `<small>${f.hint}</small>` : '';
      const lab = `<span>${f.label}${f.unit ? ` <span class="hint">(${f.unit})</span>` : ''}${hint}</span>`;
      if (f.type === 'bool') return `<div class="field">${lab}<input type="checkbox" data-key="${f.key}" ${S[f.key] ? 'checked' : ''}></div>`;
      if (f.type === 'text') return `<div class="field" style="grid-template-columns:1fr">${lab}<input type="text" data-key="${f.key}" value="${esc(S[f.key])}"></div>`;
      return `<div class="field">${lab}<input type="number" data-key="${f.key}" value="${S[f.key]}" ${f.min != null ? `min="${f.min}"` : ''} ${f.max != null ? `max="${f.max}"` : ''} step="${f.step || 'any'}"></div>`;
    }).join('');
    el.querySelectorAll('[data-key]').forEach(inp => inp.addEventListener('change', () => {
      const f = SCHEMA.find(x => x.key === inp.dataset.key);
      let v;
      if (f.type === 'bool') v = inp.checked;
      else if (f.type === 'text') v = inp.value.trim();
      else {
        v = parseFloat(inp.value);
        if (!isFinite(v)) { inp.value = S[f.key]; return; }
        if (f.min != null) v = Math.max(f.min, v);
        if (f.max != null) v = Math.min(f.max, v);
        inp.value = v;
      }
      S[f.key] = v;
      store.set('plotlet.settings', S);
      if (f.key === 'workW' || f.key === 'workH') fitView();
      updateJogHint();
      changed(true);
    }));
  }

  function renderStats() {
    const r = state.result, el = $('statsBar');
    if (!r || !state.objects.length) { el.innerHTML = '<span>Noch nichts zu plotten.</span>'; return; }
    const st = r.stats, m = v => fmtNum(mm(v) / 1000, 2) + ' m';
    const saved = st.travelBefore > 0 ? Math.round((1 - st.travel / st.travelBefore) * 100) : 0;
    const out = state.objects.filter(isOutside).length;
    el.innerHTML = [
      `<span>Linien <b>${st.polys.toLocaleString('de')}</b></span>`,
      `<span>Zeichnen <b>${m(st.draw)}</b></span>`,
      `<span>Leerfahrt <b>${m(st.travel)}</b>${S.optimize && saved > 0 ? ` (−${saved}%)` : ''}</span>`,
      `<span>Stift absetzen <b>${st.lifts.toLocaleString('de')}×</b></span>`,
      `<span>Befehle <b>${st.count.toLocaleString('de')}</b></span>`,
      `<span>Dauer ca. <b>${fmtTime(st.ms)}</b></span>`,
      st.bbox.empty ? '' : `<span>Größe <b>${fmtMm(st.bbox.w)} × ${fmtMm(st.bbox.h)} mm</b></span>`,
      out ? `<span class="bad">⚠ ${out} Objekt(e) ragen über den Rand${S.clipToArea ? ' – werden abgeschnitten' : ''}</span>` : ''
    ].join('');
  }

  /* ================================================================ Import */

  function readFile(file, as) {
    return new Promise((res, rej) => {
      const r = new FileReader();
      r.onload = () => res(r.result);
      r.onerror = () => rej(r.error);
      as === 'url' ? r.readAsDataURL(file) : r.readAsText(file);
    });
  }
  function shrinkImage(dataURL, maxDim) {
    return new Promise((res, rej) => {
      const img = new Image();
      img.onload = () => {
        const s = Math.min(1, maxDim / Math.max(img.width, img.height));
        const c = document.createElement('canvas');
        c.width = Math.max(1, Math.round(img.width * s)); c.height = Math.max(1, Math.round(img.height * s));
        const x = c.getContext('2d');
        x.fillStyle = '#fff'; x.fillRect(0, 0, c.width, c.height);
        x.drawImage(img, 0, 0, c.width, c.height);
        res(c.toDataURL('image/jpeg', 0.9));
      };
      img.onerror = () => rej(new Error('Bild konnte nicht gelesen werden'));
      img.src = dataURL;
    });
  }

  const IMAGE_DEFAULTS = { mode: 'mix', lines: 80, levels: 2, contrast: 1, gamma: 1, detail: 0.5, smooth: 1.5, amp: 1, invert: false, mask: false, showRef: false };
  const PORTRAIT_DEFAULTS = Object.assign({}, IMAGE_DEFAULTS, { lines: 70, contrast: 1.1, detail: 0.45, smooth: 1.8, mask: true });

  async function importFile(file, opts) {
    opts = opts || {};
    const name = file.name.replace(/\.[^.]+$/, '');
    const lower = file.name.toLowerCase();
    const fit = $('optFitOnImport').checked;
    try {
      if (file.type.startsWith('image/') && !lower.endsWith('.svg')) {
        const url = await shrinkImage(await readFile(file, 'url'), 800);
        const src = Object.assign({ dataURL: url }, opts.portrait ? PORTRAIT_DEFAULTS : IMAGE_DEFAULTS);
        toast('Bild wird umgewandelt …');
        await sleep(30);
        const gray = await imp.loadImageGray(url, 800);
        const o = makeObject(imp.renderImage(gray, src), 'image', opts.portrait ? 'Portrait ' + name : name, src, { x: 0, y: 0, w: gray.w, h: gray.h });
        o._gray = gray;
        addObject(o, { fit: true });
        toast(`„${name}“ umgewandelt – Stil und Feineinstellung im Reiter „Objekt“.`);
        return;
      }
      const text = await readFile(file, 'text');
      let res, kind;
      if (lower.endsWith('.hlr.svg')) { res = imp.parseHLR(text); kind = 'hlr'; }
      else if (lower.endsWith('.svg') || /^\s*(<\?xml|<svg)/i.test(text)) { res = imp.parseSVG(text, { occlude: $('optOcclude').checked }); kind = 'svg'; }
      else if (lower.endsWith('.json')) { res = imp.parseJSON(text); kind = 'json'; }
      else { addText(text, name); return; }
      if (!res.polys.length) throw new Error('Keine zeichenbaren Linien gefunden');
      const o = makeObject(res.polys, kind, name);
      addObject(o, { fit, center: true });
      res.warnings.forEach(w => log(w, 'warn'));
      toast(`„${file.name}“ importiert: ${res.polys.length.toLocaleString('de')} Linien` + (res.warnings.length ? ' (Hinweise in der Konsole)' : ''));
    } catch (e) {
      console.error(e);
      toast(`Import von „${file.name}“ fehlgeschlagen: ${e.message}`, true);
    }
  }

  function addText(text, name) {
    if (!text.trim()) { toast('Bitte zuerst Text eingeben', true); return; }
    const src = { text, align: $('txtAlign').value, lineHeight: parseFloat($('txtLine').value) || 1.6 };
    const o = makeObject(imp.textToPolys(text, src), 'text', name || text.trim().split('\n')[0].slice(0, 24), src);
    o.scale = (parseFloat($('txtSize').value) || 8) * S.stepsPerMm / 21;
    addObject(o, { fit: true, shrinkOnly: true });
  }

  function setupImport() {
    $('btnPickFile').addEventListener('click', () => $('fileInput').click());
    $('fileInput').addEventListener('change', e => { [...e.target.files].forEach(importFile); e.target.value = ''; });
    const dz = $('dropZone');
    let depth = 0;
    window.addEventListener('dragenter', e => { if (e.dataTransfer.types.includes('Files')) { depth++; document.body.classList.add('dragging'); } });
    window.addEventListener('dragleave', () => { if (--depth <= 0) { depth = 0; document.body.classList.remove('dragging'); } });
    window.addEventListener('dragover', e => e.preventDefault());
    window.addEventListener('drop', e => {
      e.preventDefault(); depth = 0; document.body.classList.remove('dragging');
      if (jobActive()) { toast('Während eines Plots kann nichts importiert werden', true); return; }
      [...e.dataTransfer.files].forEach(importFile);
    });
    dz.addEventListener('click', e => { if (e.target === dz) $('fileInput').click(); });

    $('btnPortrait').addEventListener('click', () => $('portraitInput').click());
    $('portraitInput').addEventListener('change', e => {
      const f = e.target.files[0]; e.target.value = '';
      if (f && !jobActive()) importFile(f, { portrait: true });
    });

    $('btnAddText').addEventListener('click', () => { if (!jobActive()) addText($('txtInput').value); });

    const sel = $('patName');
    sel.innerHTML = Object.entries(imp.PATTERNS).map(([k, p]) => `<option value="${k}">${p.label}</option>`).join('');
    const syncPat = () => {
      const P = imp.PATTERNS[sel.value];
      $('patParamLabel').textContent = P.param;
      $('patParam').value = P.def; $('patParam').min = P.min; $('patParam').max = P.max;
      $('patParam').disabled = !P.max;
    };
    sel.addEventListener('change', syncPat); syncPat();
    $('btnAddPattern').addEventListener('click', () => {
      if (jobActive()) return;
      const P = imp.PATTERNS[sel.value];
      const n = Math.min(P.max, Math.max(P.min, parseInt($('patParam').value) || P.def));
      const src = { name: sel.value, n };
      const o = makeObject(imp.makePattern(sel.value, n, S.stepsPerMm), 'pattern', P.label, src);
      addObject(o, sel.value === 'kalibrierung' ? { fit: false } : { fit: true });
    });

    $('btnAddJson').addEventListener('click', () => {
      if (jobActive()) return;
      try {
        const res = imp.parseJSON($('jsonInput').value);
        if (!res.polys.length) throw new Error('Keine Linien');
        addObject(makeObject(res.polys, 'json', 'Polylinien'), { fit: $('optFitOnImport').checked });
      } catch (e) { toast('JSON ungültig: ' + e.message, true); }
    });
  }

  /* ================================================================ Konsole */

  function log(msg, cls) {
    const el = $('log');
    const d = document.createElement('div');
    d.className = cls || 'info';
    const t = new Date();
    d.textContent = `${String(t.getHours()).padStart(2, '0')}:${String(t.getMinutes()).padStart(2, '0')}:${String(t.getSeconds()).padStart(2, '0')}  ${msg}`;
    el.appendChild(d);
    while (el.childNodes.length > 400) el.removeChild(el.firstChild);
    el.scrollTop = el.scrollHeight;
  }
  let quietTx = false;   // Während eines Plots nicht jeden Befehl protokollieren

  let toastTimer = null;
  function toast(msg, err) {
    const t = $('toast');
    t.textContent = msg; t.className = 'toast show' + (err ? ' err' : '');
    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => t.className = 'toast', err ? 5000 : 3000);
  }

  /* ================================================================ Verbindung & Befehle */

  let mutex = Promise.resolve();
  function withLock(fn) { const p = mutex.then(fn); mutex = p.catch(() => {}); return p; }

  async function exec(text, est) {
    if (!state.link) throw new Error('Nicht verbunden');
    if (!quietTx) log('→ ' + text, 'tx');
    const timeout = (est || 50) * 1.5 + S.timeoutExtra;
    await state.link.send(text, timeout, est);
  }

  function cmdEst(mx, my) { return (S.simultaneous ? Math.max(Math.abs(mx), Math.abs(my)) : Math.abs(mx) + Math.abs(my)) * S.msPerStep + S.cmdOverhead; }

  // Fährt relativ in Papier-Koordinaten, aufgeteilt in Häppchen
  async function moveRel(dx, dy) {
    const n = Math.max(1, Math.ceil((Math.abs(dx) + Math.abs(dy)) / S.maxSegment));
    let doneX = 0, doneY = 0;
    for (let k = 1; k <= n; k++) {
      const tx = Math.round(dx * k / n), ty = Math.round(dy * k / n);
      const sx = tx - doneX, sy = ty - doneY;
      const [mx, my] = tp.machineDelta(sx, sy, S);
      if (mx || my) await exec(`l${mx},${my}`, cmdEst(mx, my));
      state.pos.x += sx; state.pos.y += sy;
      doneX = tx; doneY = ty;
      updatePosUI();
    }
  }
  async function moveAbs(x, y) { await moveRel(Math.round(x - state.pos.x), Math.round(y - state.pos.y)); }
  async function pen(stateWanted) {
    await exec(`Z${stateWanted === 'down' ? S.penDown : S.penUp}`, S.zDelay + S.cmdOverhead);
    state.pos.pen = stateWanted;
    updatePosUI();
  }

  async function connect() {
    if (state.link) { await disconnect(); return; }
    const type = $('connType').value;
    const Cls = type === 'serial' ? conn.SerialLink : type === 'ble' ? conn.BleLink : conn.SimLink;
    if (!Cls.supported()) {
      toast(type === 'serial' ? 'Web Serial wird nicht unterstützt – bitte Chrome oder Edge verwenden.' : 'Web Bluetooth wird nicht unterstützt – bitte Chrome oder Edge verwenden.', true);
      return;
    }
    state.connecting = true; updateConnUI();
    const link = new Cls(S, log, msg => onLost(link, msg));
    try {
      const name = await link.connect();
      state.link = link;
      state.pos = { x: 0, y: 0, pen: 'up' };
      log(`Verbunden: ${name}`, 'ok');
      log('Position auf 0,0 gesetzt – der Stift sollte jetzt am Startpunkt (oben Mitte) stehen.', 'dim');
      toast('Verbunden mit ' + name);
    } catch (e) {
      if (e && e.name === 'NotFoundError') log('Kein Gerät ausgewählt.', 'dim');
      else { log('Verbindung fehlgeschlagen: ' + (e.message || e), 'err'); toast('Verbindung fehlgeschlagen: ' + (e.message || e), true); }
      try { await link.disconnect(); } catch (x) {}
    } finally {
      state.connecting = false; updateConnUI(); updatePosUI(); requestDraw();
    }
  }
  async function disconnect() {
    if (jobActive()) {
      if (!confirm('Ein Plot läuft. Wirklich trennen? Der Auftrag wird abgebrochen.')) return;
      state.job.stop = true; state.job.paused = false;
    }
    const l = state.link; state.link = null;
    if (l) await l.disconnect();
    log('Verbindung getrennt.', 'dim');
    updateConnUI(); requestDraw();
  }
  function onLost(link, msg) {
    if (state.link !== link) return;
    state.link = null;
    log(msg, 'err'); toast(msg, true);
    if (state.job) { state.job.stop = true; state.job.paused = false; }
    updateConnUI(); requestDraw();
  }

  function updateConnUI() {
    const l = state.link, dot = $('connDot');
    dot.className = 'dot' + (l ? (jobActive() ? ' busy' : ' on') : state.connecting ? ' busy' : '');
    $('connLabel').textContent = state.connecting ? 'Verbinde …' : l ? (l.kind === 'sim' ? 'Simulator' : l.kind === 'ble' ? 'Bluetooth verbunden' : 'USB verbunden') : 'Nicht verbunden';
    const b = $('btnConnect');
    b.textContent = l ? 'Trennen' : 'Verbinden';
    b.className = 'btn ' + (l ? '' : 'primary');
    b.disabled = state.connecting;
    $('connType').disabled = !!l || state.connecting;
    updateJobUI();
  }
  function updatePosUI() {
    $('posX').innerHTML = `${fmtMm(state.pos.x)} mm <small>${Math.round(state.pos.x)}</small>`;
    $('posY').innerHTML = `${fmtMm(state.pos.y)} mm <small>${Math.round(state.pos.y)}</small>`;
    $('posPen').textContent = state.pos.pen === 'down' ? 'unten' : 'oben';
    requestDraw();
  }
  function updateJogHint() {
    $('jogStepHint').textContent = `Schritte (≈ ${fmtMm(state.jogStep)} mm)`;
  }

  function manual(fn) {
    if (!state.link) { toast('Bitte zuerst verbinden (oder „Simulator“ wählen)', true); return; }
    if (jobActive()) { toast('Während eines Plots nicht möglich', true); return; }
    return withLock(async () => {
      try { await fn(); } catch (e) { log(e.message, 'err'); }
    });
  }

  function setupControls() {
    document.querySelectorAll('[data-jog]').forEach(b => b.addEventListener('click', () => {
      const [jx, jy] = b.dataset.jog.split(',').map(Number);
      manual(() => moveRel(jx * state.jogStep, jy * state.jogStep));
    }));
    document.querySelectorAll('#jogSteps button').forEach(b => b.addEventListener('click', () => {
      document.querySelectorAll('#jogSteps button').forEach(x => x.classList.toggle('on', x === b));
      state.jogStep = +b.dataset.step; updateJogHint();
    }));
    $('btnPenUp').addEventListener('click', () => manual(() => pen('up')));
    $('btnPenDown').addEventListener('click', () => manual(() => pen('down')));
    $('btnGoHome').addEventListener('click', () => manual(async () => { if (state.pos.pen !== 'up') await pen('up'); await moveAbs(0, 0); }));
    $('btnSetOrigin').addEventListener('click', () => {
      if (jobActive()) return;
      state.pos.x = 0; state.pos.y = 0; updatePosUI();
      log('Aktuelle Position ist jetzt der Nullpunkt.', 'ok');
    });
    $('btnFrame').addEventListener('click', () => {
      const r = ensureResult();
      if (!r.polys.length) { toast('Nichts zum Abfahren', true); return; }
      const b = r.stats.bbox;
      manual(async () => {
        log(`Fahre Rahmen ab: ${fmtMm(b.w)} × ${fmtMm(b.h)} mm`, 'info');
        if (state.pos.pen !== 'up') await pen('up');
        const back = [state.pos.x, state.pos.y];
        for (const [x, y] of [[b.x, b.y], [b.x + b.w, b.y], [b.x + b.w, b.y + b.h], [b.x, b.y + b.h], [b.x, b.y]]) await moveAbs(x, y);
        await moveAbs(back[0], back[1]);
        log('Rahmen fertig.', 'ok');
      });
    });
    $('btnConnect').addEventListener('click', connect);

    const hist = []; let hi = 0;
    $('cmdForm').addEventListener('submit', e => {
      e.preventDefault();
      const inp = $('cmdInput'), text = inp.value.trim();
      if (!text) return;
      const c = tp.parseRaw(text);
      if (!c) { log(`Ungültiger Befehl „${text}“ – erlaubt: l<dx>,<dy> oder Z<0–180>`, 'err'); return; }
      hist.push(text); hi = hist.length; inp.value = '';
      manual(async () => {
        if (c.t === 'l') {
          await exec(text, cmdEst(c.mx, c.my));
          state.pos.x += c.mx * (S.invertX ? -1 : 1);
          state.pos.y += c.my * (S.invertY ? -1 : 1) / S.yScale;
        } else {
          await exec(text, S.zDelay);
          state.pos.pen = Math.abs(c.a - S.penDown) < Math.abs(c.a - S.penUp) ? 'down' : 'up';
        }
        updatePosUI();
      });
    });
    $('cmdInput').addEventListener('keydown', e => {
      if (e.key === 'ArrowUp' && hi > 0) { e.preventDefault(); e.target.value = hist[--hi]; }
      if (e.key === 'ArrowDown') { e.preventDefault(); hi = Math.min(hist.length, hi + 1); e.target.value = hist[hi] || ''; }
    });
    $('btnClearLog').addEventListener('click', () => $('log').innerHTML = '');
  }

  /* ================================================================ Plot-Auftrag */

  const jobActive = () => !!(state.job && state.job.running);
  let wakeLock = null;

  function resetDone() { state.done = { path: null, idx: 0 }; }
  function advanceDone(cmds, upto) {
    if (!state.done.path) state.done.path = new Path2D();
    const p = state.done.path;
    for (let i = state.done.idx; i < upto; i++) {
      const c = cmds[i];
      if (c.t === 'l' && c.pen === 'down') {
        const prev = i > 0 ? cmds[i - 1] : { x: 0, y: 0 };
        p.moveTo(prev.x, prev.y); p.lineTo(c.x, c.y);
      }
    }
    state.done.idx = Math.max(state.done.idx, upto);
  }

  // custom: { cmds, label, kind } – z. B. Korrektur-Linien aus der Kamera-Prüfung statt der ganzen Zeichnung
  async function startJob(from, custom) {
    from = from || 0;
    if (!state.link) { toast('Bitte zuerst verbinden – oder oben „Simulator“ wählen, um den Plot zu testen.', true); return; }
    if (jobActive()) return;
    let cmds;
    if (custom) cmds = custom.cmds;
    else {
      const r = ensureResult();
      if (!r.cmds.length || !r.polys.length) { toast('Nichts zu plotten', true); return; }
      cmds = r.cmds;
    }
    const job = state.job = { running: true, paused: false, stop: false, cmds, index: from, from, total: cmds.length, custom: custom || null,
      t0: performance.now(), pausedMs: 0, pauseStart: 0, doneMs: 0, totalMs: cmds.slice(from).reduce((s, c) => s + c.ms, 0) };
    if (from === 0) resetDone(); else { resetDone(); advanceDone(cmds, from); }
    $('btnResume').hidden = true;
    if ('wakeLock' in navigator) navigator.wakeLock.request('screen').then(l => { wakeLock = l; }, () => {});
    updateJobUI(); updateConnUI(); renderObjectPanel();
    const what = custom ? custom.label || 'Sonderauftrag' : 'Plot';
    log(from ? `${what} wird ab Befehl ${from + 1} fortgesetzt …` : `${what} gestartet: ${cmds.length.toLocaleString('de')} Befehle, ca. ${fmtTime(job.totalMs)}`, 'ok');
    const uiTimer = setInterval(updateJobUI, 250);

    await withLock(async () => {
      quietTx = true;
      try {
        // Vorbereitung: Stift hoch, zur Startposition, Stiftzustand wiederherstellen
        await pen('up');
        const start = from === 0 ? [0, 0] : [cmds[from - 1].x, cmds[from - 1].y];
        if (Math.round(state.pos.x) !== start[0] || Math.round(state.pos.y) !== start[1]) {
          log(`Fahre zur Startposition (${start[0]}, ${start[1]}) …`, 'dim');
          await moveAbs(start[0], start[1]);
        }
        if (from > 0 && cmds[from - 1].pen === 'down') await pen('down');
        state.pos.x = start[0]; state.pos.y = start[1];

        for (let i = from; i < cmds.length; i++) {
          if (job.paused && !job.stop) {
            const wasDown = state.pos.pen === 'down';
            if (wasDown) await pen('up');
            log('Pausiert.', 'warn');
            while (job.paused && !job.stop) await sleep(100);
            if (job.stop) break;
            log('Weiter …', 'info');
            if (wasDown) await pen('down');
          }
          if (job.stop) break;
          // Kamera-Prüfpunkt: nur wenn der Stift gerade oben ist, damit keine Linie unterbrochen wird
          if (i > from && cmds[i - 1].pen === 'up' && PL.hooks.wantCheck && PL.hooks.wantCheck(job, i)) {
            await runCheckpoint(job, i);
            if (job.stop) break;
          }
          const c = cmds[i];
          try {
            await exec(c.text, c.ms);
          } catch (e) {
            if (e instanceof conn.TimeoutError) {
              log(`${e.message} – Auftrag pausiert. „Weiter“ setzt mit dem nächsten Befehl fort.`, 'err');
              job.paused = true; job.pauseStart = performance.now();
              toast('Keine Antwort vom Plotter – Auftrag pausiert', true);
            } else throw e;
          }
          state.pos.x = c.x; state.pos.y = c.y; state.pos.pen = c.pen;
          job.index = i + 1; job.doneMs += c.ms;
          advanceDone(cmds, i + 1);
          requestDraw();
        }
        if (job.stop) {
          if (state.link) { try { await pen('up'); } catch (e) {} }
          log(`Gestoppt nach Befehl ${job.index} von ${cmds.length}.`, 'warn');
          if (job.index < cmds.length && state.link !== null) {
            const b = $('btnResume');
            b.textContent = `↻ Ab Befehl ${job.index + 1} fortsetzen`;
            b.hidden = false;
            b.onclick = () => startJob(job.index, job.custom);
          }
        } else {
          job.finished = true;
          log(`Fertig! Dauer ${fmtTime(performance.now() - job.t0 - job.pausedMs)}.`, 'ok');
          toast('Plot fertig 🎉');
          chime();
        }
      } catch (e) {
        log('Plot abgebrochen: ' + e.message, 'err');
        toast('Plot abgebrochen: ' + e.message, true);
        if (job.index > from && job.index < cmds.length) {
          const b = $('btnResume');
          b.textContent = `↻ Ab Befehl ${job.index + 1} fortsetzen`;
          b.hidden = false;
          b.onclick = () => startJob(job.index, job.custom);
        }
      } finally {
        quietTx = false;
        job.running = false;
        clearInterval(uiTimer);
        try { if (wakeLock) wakeLock.release(); } catch (e) {}
        wakeLock = null;
        updatePosUI(); updateJobUI(); updateConnUI(); renderObjectPanel();
        if (state.dirty) computeNow();
        requestDraw();
      }
    });
    if (PL.hooks.jobEnd) { try { await PL.hooks.jobEnd(job); } catch (e) { log('KI: ' + e.message, 'err'); } }
  }

  // Unterbricht den Plot kurz für die Kamera: parken, prüfen, ggf. Versatz ausgleichen und fehlende Linien nachzeichnen
  async function runCheckpoint(job, i) {
    const cmds = job.cmds, back = [cmds[i - 1].x, cmds[i - 1].y], t0 = performance.now();
    const inline = {
      pen, moveAbs,
      shift(dx, dy) { state.pos.x += dx; state.pos.y += dy; updatePosUI(); },
      async plotPolys(polys) {
        for (const p of polys) {
          if (job.stop || !p.length) break;
          if (state.pos.pen !== 'up') await pen('up');
          await moveAbs(p[0][0], p[0][1]);
          await pen('down');
          for (let k = 1; k < p.length; k++) await moveAbs(p[k][0], p[k][1]);
        }
        if (state.pos.pen !== 'up') await pen('up');
      }
    };
    try { await PL.hooks.checkpoint({ job, index: i, cmds, inline }); }
    catch (e) { log('Kamera-Prüfung fehlgeschlagen: ' + e.message, 'err'); }
    if (state.link) {
      if (state.pos.pen !== 'up') await pen('up');
      await moveAbs(back[0], back[1]);
    }
    job.pausedMs += performance.now() - t0;   // zählt nicht zur Restzeit-Schätzung
  }

  // Polylinien (Papier-Schritte), die bis Befehl upto tatsächlich gezeichnet wurden
  function drawnPolys(cmds, upto) {
    const out = [];
    let cur = null, px = 0, py = 0;
    for (let i = 0; i < Math.min(upto, cmds.length); i++) {
      const c = cmds[i];
      if (c.t === 'l') {
        if (c.pen === 'down') { if (!cur) { cur = [[px, py]]; out.push(cur); } cur.push([c.x, c.y]); }
        else cur = null;
        px = c.x; py = c.y;
      } else if (c.pen === 'up') cur = null;
    }
    return out;
  }

  function plotPolys(polys, label) {
    let p = polys.filter(x => x.length > 1).map(x => x.map(([a, b]) => [a, b]));
    if (!p.length) { toast('Keine Linien zum Nachzeichnen', true); return; }
    p = geo.optimizeOrder(p, [0, 0]);
    return startJob(0, { cmds: tp.build(p, S), label: label || 'Korrektur', kind: 'correction' });
  }

  // KI-Ergebnis als Objekt auf die Karte legen. frame: Koordinatenrahmen der Polylinien (z. B. Bildgröße)
  function addPolys(polys, name, frame, source) {
    if (jobActive()) { toast('Während eines Plots kann nichts hinzugefügt werden', true); return null; }
    const clean = polys.filter(p => p.length > 1);
    if (!clean.length) { toast('Die KI hat keine Linien gefunden', true); return null; }
    const o = makeObject(clean, 'ki', name, source || {}, frame);
    addObject(o, { fit: true, keepTab: true });
    return o;
  }

  function togglePause() {
    const j = state.job;
    if (!jobActive()) return;
    j.paused = !j.paused;
    if (j.paused) j.pauseStart = performance.now();
    else if (j.pauseStart) { j.pausedMs += performance.now() - j.pauseStart; j.pauseStart = 0; }
    updateJobUI();
  }
  function stopJob() {
    const j = state.job;
    if (!jobActive()) return;
    j.stop = true;
    if (j.paused && j.pauseStart) j.pausedMs += performance.now() - j.pauseStart;
    j.paused = false;
    log('Stopp angefordert – der laufende Befehl wird noch beendet …', 'warn');
    updateJobUI();
  }

  function updateJobUI() {
    const j = state.job, active = jobActive();
    const r = state.result;
    $('btnStart').disabled = active || !state.objects.length;
    $('btnPause').disabled = !active || j.stop;
    $('btnPause').textContent = active && j.paused ? '▶ Weiter' : '❚❚ Pause';
    $('btnStop').disabled = !active || j.stop;
    document.querySelectorAll('.jog button, #btnSetOrigin, #btnFrame, #cmdForm button').forEach(b => b.disabled = active);
    document.body.classList.toggle('job-active', active);
    const times = $('jobTimes');
    if (!j) {
      $('progBar').style.width = '0';
      $('progText').textContent = r && r.cmds.length > 1 ? `Bereit · ca. ${fmtTime(r.stats.ms)}` : 'Bereit';
      $('progPct').textContent = '';
      times.innerHTML = '';
      return;
    }
    if (active) updatePosUI();
    const pct = j.total ? j.index / j.total : 0;
    $('progBar').style.width = (pct * 100).toFixed(1) + '%';
    $('progPct').textContent = Math.floor(pct * 100) + '%';
    const now = performance.now();
    const pausedNow = j.paused && j.pauseStart ? now - j.pauseStart : 0;
    const elapsed = now - j.t0 - j.pausedMs - pausedNow;
    const remEst = j.totalMs - j.doneMs;
    const factor = j.doneMs > 8000 ? Math.min(4, Math.max(0.25, elapsed / j.doneMs)) : 1;
    const rem = remEst * factor;
    if (active) {
      $('progText').textContent = j.stop ? 'Wird gestoppt …' : j.paused ? 'Pausiert' : `Befehl ${j.index.toLocaleString('de')} / ${j.total.toLocaleString('de')}`;
      const end = new Date(Date.now() + rem);
      times.innerHTML = `<span>Vergangen</span><span>${fmtTime(elapsed)}</span><span>Verbleibend ca.</span><span>${fmtTime(rem)}</span><span>Fertig gegen</span><span>${end.toLocaleTimeString('de', { hour: '2-digit', minute: '2-digit' })} Uhr</span>`;
    } else {
      $('progText').textContent = j.finished ? 'Fertig' : `Gestoppt bei ${j.index.toLocaleString('de')} / ${j.total.toLocaleString('de')}`;
      times.innerHTML = `<span>Dauer</span><span>${fmtTime(elapsed)}</span>`;
    }
    document.title = active ? `${Math.floor(pct * 100)}% · Plotlet Studio` : 'Plotlet Studio';
  }

  function chime() {
    try {
      const ac = new (window.AudioContext || window.webkitAudioContext)();
      [660, 880].forEach((f, i) => {
        const o = ac.createOscillator(), g = ac.createGain();
        o.frequency.value = f; o.connect(g); g.connect(ac.destination);
        const t = ac.currentTime + i * 0.18;
        g.gain.setValueAtTime(0.0001, t); g.gain.exponentialRampToValueAtTime(0.2, t + 0.02); g.gain.exponentialRampToValueAtTime(0.0001, t + 0.35);
        o.start(t); o.stop(t + 0.4);
      });
    } catch (e) {}
  }

  /* ================================================================ Projekt & Export */

  function download(name, text, type) {
    const a = document.createElement('a');
    a.href = URL.createObjectURL(new Blob([text], { type }));
    a.download = name;
    document.body.appendChild(a); a.click(); a.remove();
    setTimeout(() => URL.revokeObjectURL(a.href), 2000);
  }
  const round2 = v => Math.round(v * 100) / 100;

  function serializeProject() {
    return {
      app: 'plotlet-studio', version: 1,
      settings: S,
      objects: state.objects.map(o => ({
        name: o.name, kind: o.kind, source: o.source, w: o.w, h: o.h, cx: o.cx, cy: o.cy, scale: o.scale, rot: o.rot, fx: o.fx, fy: o.fy,
        polys: o.polys.map(p => p.map(([x, y]) => [round2(x), round2(y)]))
      }))
    };
  }
  function loadProject(data, withSettings) {
    if (!data || !Array.isArray(data.objects)) throw new Error('Keine Plotlet-Studio-Projektdatei');
    if (withSettings && data.settings) { Object.assign(S, DEFAULTS, data.settings); store.set('plotlet.settings', S); renderSettings(); }
    state.objects = data.objects.map(o => Object.assign({ fx: 1, fy: 1, rot: 0 }, o, { id: nextId++ }));
    state.sel = null;
    changed(true);
  }
  let saveTimer = null, saveWarned = false;
  function saveProjectSoon() {
    clearTimeout(saveTimer);
    saveTimer = setTimeout(() => {
      if (!store.set('plotlet.project', serializeProject()) && !saveWarned) {
        saveWarned = true;
        log('Projekt ist zu groß für die automatische Sicherung im Browser – bitte „Speichern“ benutzen.', 'warn');
      }
    }, 800);
  }

  function exportSVG() {
    const r = ensureResult();
    const W = S.workW, H = S.workH, k = 1 / S.stepsPerMm;
    const d = r.polys.map(p => 'M' + p.map(([x, y]) => `${round2((x + W / 2) * k)} ${round2(y * k)}`).join(' L')).join(' ');
    return `<?xml version="1.0" encoding="UTF-8"?>
<svg xmlns="http://www.w3.org/2000/svg" width="${round2(W * k)}mm" height="${round2(H * k)}mm" viewBox="0 0 ${round2(W * k)} ${round2(H * k)}">
  <path d="${d}" fill="none" stroke="black" stroke-width="${S.penWidth}" stroke-linecap="round" stroke-linejoin="round"/>
</svg>
`;
  }

  function setupProject() {
    $('btnSaveProject').addEventListener('click', () => download('plotlet-projekt.json', JSON.stringify(serializeProject()), 'application/json'));
    $('btnOpenProject').addEventListener('click', () => $('projectInput').click());
    $('projectInput').addEventListener('change', async e => {
      const f = e.target.files[0]; e.target.value = '';
      if (!f || jobActive()) return;
      try {
        const data = JSON.parse(await readFile(f, 'text'));
        pushUndo();
        loadProject(data, confirm('Auch die Maschinen-Einstellungen aus dem Projekt übernehmen?'));
        toast('Projekt geladen');
      } catch (err) { toast('Projekt konnte nicht geladen werden: ' + err.message, true); }
    });
    $('btnClear').addEventListener('click', () => {
      if (!state.objects.length || jobActive()) return;
      pushUndo(); state.objects = []; state.sel = null; changed(true);
      toast('Alle Objekte entfernt – Strg+Z macht es rückgängig');
    });
    const menu = $('exportMenu');
    $('btnExport').addEventListener('click', e => { e.stopPropagation(); menu.classList.toggle('open'); });
    document.addEventListener('click', () => menu.classList.remove('open'));
    menu.querySelectorAll('[data-export]').forEach(b => b.addEventListener('click', () => {
      const r = ensureResult();
      if (!r.polys.length) { toast('Nichts zu exportieren', true); return; }
      const t = b.dataset.export;
      if (t === 'cmd') download('plotlet-befehle.txt', r.cmds.map(c => c.text).join('\n') + '\n', 'text/plain');
      if (t === 'svg') download('plotlet-pfade.svg', exportSVG(), 'image/svg+xml');
      if (t === 'json') download('plotlet-polylinien.json', JSON.stringify(r.polys.map(p => p.map(([x, y]) => [round2(x), round2(y)]))), 'application/json');
    }));
    $('btnUndo').addEventListener('click', undo);
    $('btnRedo').addEventListener('click', redo);
    $('btnResetSettings').addEventListener('click', () => {
      if (!confirm('Alle Maschinen-Einstellungen auf Standard zurücksetzen?')) return;
      Object.assign(S, DEFAULTS); store.set('plotlet.settings', S); renderSettings(); fitView(); changed(true);
    });
  }

  /* ================================================================ Start */

  function setupTheme() {
    const saved = store.get('plotlet.theme', null);
    const dark = saved ? saved === 'dark' : matchMedia('(prefers-color-scheme: dark)').matches;
    document.documentElement.dataset.theme = dark ? 'dark' : 'light';
    readColors();
    $('btnTheme').addEventListener('click', () => {
      const t = document.documentElement.dataset.theme === 'dark' ? 'light' : 'dark';
      document.documentElement.dataset.theme = t;
      store.set('plotlet.theme', t);
      readColors(); requestDraw();
    });
  }

  function setupKeys() {
    window.addEventListener('keydown', e => {
      const inField = /INPUT|TEXTAREA|SELECT/.test(document.activeElement.tagName);
      if ((e.ctrlKey || e.metaKey) && !inField) {
        if (e.key.toLowerCase() === 'z' && !e.shiftKey) { e.preventDefault(); undo(); return; }
        if (e.key.toLowerCase() === 'y' || (e.key.toLowerCase() === 'z' && e.shiftKey)) { e.preventDefault(); redo(); return; }
        if (e.key.toLowerCase() === 'd') { e.preventDefault(); const o = selected(); if (o) objAction(o, 'dup'); return; }
      }
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 's') { e.preventDefault(); $('btnSaveProject').click(); return; }
      if (inField) return;
      if (e.code === 'Space') { spaceDown = true; canvas.style.cursor = 'grab'; e.preventDefault(); return; }
      const o = selected();
      if ((e.key === 'Delete' || e.key === 'Backspace') && o) { e.preventDefault(); objAction(o, 'del'); return; }
      if (e.key === 'Escape') { state.sel = null; renderObjectPanel(); requestDraw(); return; }
      if (e.key === 'f' || e.key === 'F') { fitView(); return; }
      if (o && !jobActive() && e.key.startsWith('Arrow')) {
        e.preventDefault();
        const d = (e.shiftKey ? 10 : 1) * S.stepsPerMm;
        if (!e.repeat) pushUndo();
        if (e.key === 'ArrowLeft') o.cx -= d;
        if (e.key === 'ArrowRight') o.cx += d;
        if (e.key === 'ArrowUp') o.cy -= d;
        if (e.key === 'ArrowDown') o.cy += d;
        changed(false);
      }
    });
    window.addEventListener('keyup', e => { if (e.code === 'Space') { spaceDown = false; canvas.style.cursor = 'default'; } });
  }

  function init() {
    setupTheme();
    renderSettings();
    setupImport();
    setupControls();
    setupProject();
    setupKeys();
    $('btnStart').addEventListener('click', () => startJob(0));
    $('btnPause').addEventListener('click', togglePause);
    $('btnStop').addEventListener('click', stopJob);
    ['showTravel', 'showGrid', 'showOrder'].forEach(id => $(id).addEventListener('change', requestDraw));
    $('btnZoomIn').addEventListener('click', () => zoomAt(wrap.clientWidth / 2, wrap.clientHeight / 2, 1.25));
    $('btnZoomOut').addEventListener('click', () => zoomAt(wrap.clientWidth / 2, wrap.clientHeight / 2, 0.8));
    $('btnZoomFit').addEventListener('click', fitView);
    new ResizeObserver(() => { resize(); if (!state.view.user && wrap.clientWidth > 0) fitView(); }).observe(wrap);
    window.addEventListener('beforeunload', e => { if (jobActive()) { e.preventDefault(); e.returnValue = ''; } });

    const missing = [];
    if (!('serial' in navigator)) missing.push('USB (Web Serial)');
    if (!('bluetooth' in navigator)) missing.push('Bluetooth (Web Bluetooth)');
    if (missing.length) {
      const b = $('banner');
      b.hidden = false;
      b.textContent = `Dieser Browser unterstützt ${missing.join(' und ')} nicht. Für die Verbindung zum Plotter bitte Chrome oder Edge verwenden – Gestalten, Export und Simulator funktionieren trotzdem.`;
    }

    const saved = store.get('plotlet.project', null);
    if (saved && saved.objects && saved.objects.length) {
      try { loadProject(saved, false); log(`Letztes Projekt wiederhergestellt (${saved.objects.length} Objekt(e)).`, 'dim'); } catch (e) {}
    }
    else {
      // Erster Start: Beispielzeichnung laden
      const P = imp.PATTERNS.totoroSimple;
      const o = makeObject(imp.makePattern('totoroSimple', 0, S.stepsPerMm), 'pattern', P.label, { name: 'totoroSimple', n: 0 });
      fitObject(o);
      state.objects.push(o);
      changed(true);
    }
    renderObjectPanel();
    updateJogHint(); updatePosUI(); updateConnUI();
    computeNow();
    resize(); fitView();
    log('Willkommen bei Plotlet Studio. Stift an den Startpunkt (oben Mitte) stellen, dann verbinden.', 'info');
  }

  // Ersetzt die ganze Karte in einem Schritt (Selfie-Modus). items: [{ polys, frame, name, kind, source, box }]
  // box = Bereich in Schritten, in den das Objekt (Seitenverhältnis bleibt) eingepasst und zentriert wird
  function cardObjects(items) {
    const objects = [];
    for (const it of items) {
      const clean = it.polys.filter(p => p.length > 1);
      if (!clean.length) continue;
      const o = makeObject(clean, it.kind || 'ki', it.name || 'KI', it.source || {}, it.frame);
      const b = it.box, bw = b.x1 - b.x0, bh = b.y1 - b.y0;
      o.scale = Math.min(bw / o.w, bh / o.h);
      o.cx = (b.x0 + b.x1) / 2; o.cy = (b.y0 + b.y1) / 2;
      objects.push(o);
    }
    return objects;
  }

  function setCard(items) {
    if (jobActive()) return false;
    pushUndo();
    state.objects = cardObjects(items);
    state.sel = null;
    changed(true);
    computeNow();
    return true;
  }

  PL.app = {
    S, state, log, toast, jobActive, requestDraw, addPolys, plotPolys, drawnPolys, ensureResult, showTab,
    fmtMm, mm, esc, safeRect, setCard,
    estimateCard: items => planObjects(cardObjects(items)).stats.ms,
    textPolys: text => imp.textToPolys(text, { align: 'center', lineHeight: 1.5 }),
    startPlot: () => startJob(0),
    connect: () => (state.link ? Promise.resolve() : connect()),
    isConnected: () => !!state.link,
    // Tatsächliche Stiftposition weicht um (dx, dy) Schritte ab (z. B. Schrittverlust) -> nächste Fahrten gleichen das aus
    shiftPos(dx, dy) { state.pos.x += dx; state.pos.y += dy; updatePosUI(); }
  };

  init();
})();
