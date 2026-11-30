// Kamera: 4K-Bild per getUserMedia, schwebendes Kamerafenster über der Zeichenfläche,
// ziehbare Vierecke (Auswahl, Kalibrierung) und Einblenden von Linien per Homographie.
// Alle Bildkoordinaten sind normiert (0..1 bezogen auf das volle Kamerabild).
var PL = window.PL || (window.PL = {});

PL.camera = (function () {
  const $ = id => document.getElementById(id);
  const sleep = ms => new Promise(r => setTimeout(r, ms));
  let stream = null, video, overlay, octx, win, body;
  let drag = null, timer = null;

  const cam = {
    quads: {},        // name -> { pts, color, editable, labels: [..4], edgeLabel, visible }
    lines: null,      // () => [{ polys: [[[u, v], ...]], color, width, alpha }]
    onQuadChange: null,
    info: ''
  };

  /* ---------------------------------------------------------------- Homographie */

  // Berechnet H (3×3, zeilenweise) mit H·src[i] ~ dst[i] für 4 Punktpaare
  function solveH(src, dst) {
    const A = [], b = [];
    for (let i = 0; i < 4; i++) {
      const [x, y] = src[i], [u, v] = dst[i];
      A.push([x, y, 1, 0, 0, 0, -u * x, -u * y]); b.push(u);
      A.push([0, 0, 0, x, y, 1, -v * x, -v * y]); b.push(v);
    }
    for (let c = 0; c < 8; c++) {
      let p = c;
      for (let r = c + 1; r < 8; r++) if (Math.abs(A[r][c]) > Math.abs(A[p][c])) p = r;
      [A[c], A[p]] = [A[p], A[c]]; [b[c], b[p]] = [b[p], b[c]];
      const d = A[c][c];
      if (Math.abs(d) < 1e-12) return null;
      for (let r = 0; r < 8; r++) {
        if (r === c) continue;
        const f = A[r][c] / d;
        if (!f) continue;
        for (let k = c; k < 8; k++) A[r][k] -= f * A[c][k];
        b[r] -= f * b[c];
      }
    }
    const h = b.map((v, i) => v / A[i][i]);
    h.push(1);
    return h;
  }
  function applyH(h, x, y) {
    const w = h[6] * x + h[7] * y + h[8];
    return [(h[0] * x + h[1] * y + h[2]) / w, (h[3] * x + h[4] * y + h[5]) / w];
  }

  /* ---------------------------------------------------------------- Stream */

  const supported = () => !!(navigator.mediaDevices && navigator.mediaDevices.getUserMedia);
  const running = () => !!(stream && stream.active && video.videoWidth);

  async function listDevices() {
    if (!supported()) return [];
    const all = await navigator.mediaDevices.enumerateDevices();
    return all.filter(d => d.kind === 'videoinput').map((d, i) => ({ id: d.deviceId, label: d.label || `Kamera ${i + 1}` }));
  }

  async function start(deviceId) {
    stop();
    if (!supported()) throw new Error('Dieser Browser kann nicht auf Kameras zugreifen');
    const v = { width: { ideal: 3840 }, height: { ideal: 2160 }, frameRate: { ideal: 30 } };
    if (deviceId) v.deviceId = { exact: deviceId };
    stream = await navigator.mediaDevices.getUserMedia({ video: v, audio: false });
    video.srcObject = stream;
    await video.play();
    for (let k = 0; k < 40 && !video.videoWidth; k++) await sleep(50);
    const track = stream.getVideoTracks()[0];
    const s = track.getSettings ? track.getSettings() : {};
    // Dauerhafter Autofokus, falls die Kamera das kann
    try { await track.applyConstraints({ advanced: [{ focusMode: 'continuous' }] }); } catch (e) {}
    cam.info = `${s.width || video.videoWidth}×${s.height || video.videoHeight}` + (s.frameRate ? ` · ${Math.round(s.frameRate)} fps` : '');
    $('camWinInfo').textContent = cam.info;
    track.addEventListener('ended', () => { stop(); PL.app && PL.app.log('Kamera wurde getrennt.', 'warn'); });
    show(true);
    return { id: s.deviceId || deviceId, label: track.label, info: cam.info };
  }

  function stop() {
    if (stream) stream.getTracks().forEach(t => t.stop());
    stream = null;
    if (video) video.srcObject = null;
    $('camWinInfo') && ($('camWinInfo').textContent = 'aus');
    redraw();
  }

  // Wartet, bis die Kamera ein neues Bild geliefert hat (nach Bewegungen des Plotters)
  async function freshFrame(delayMs) {
    if (delayMs) await sleep(delayMs);
    for (let k = 0; k < 2; k++) {
      if (video.requestVideoFrameCallback) await new Promise(r => { video.requestVideoFrameCallback(() => r()); setTimeout(r, 300); });
      else await sleep(60);
    }
  }

  // Liefert { dataURL, w, h } – optional ausgeschnitten (crop: [x0, y0, x1, y1] normiert)
  function grab(opts) {
    opts = opts || {};
    if (!running()) throw new Error('Kamera ist nicht eingeschaltet (Reiter „KI“ → Kamera)');
    const vw = video.videoWidth, vh = video.videoHeight;
    let sx = 0, sy = 0, sw = vw, sh = vh;
    if (opts.crop) {
      const [x0, y0, x1, y1] = opts.crop;
      sx = Math.max(0, Math.round(Math.min(x0, x1) * vw)); sy = Math.max(0, Math.round(Math.min(y0, y1) * vh));
      sw = Math.max(8, Math.round(Math.abs(x1 - x0) * vw)); sh = Math.max(8, Math.round(Math.abs(y1 - y0) * vh));
      sw = Math.min(sw, vw - sx); sh = Math.min(sh, vh - sy);
    }
    const s = Math.min(1, (opts.maxDim || 4096) / Math.max(sw, sh));
    const c = document.createElement('canvas');
    c.width = Math.round(sw * s); c.height = Math.round(sh * s);
    c.getContext('2d').drawImage(video, sx, sy, sw, sh, 0, 0, c.width, c.height);
    return { dataURL: c.toDataURL('image/jpeg', opts.quality || 0.92), w: c.width, h: c.height };
  }
  async function grabFresh(opts) {
    opts = opts || {};
    if (!running()) throw new Error('Kamera ist nicht eingeschaltet (Reiter „KI“ → Kamera)');
    await freshFrame(opts.delay || 0);
    return grab(opts);
  }
  const size = () => [video.videoWidth || 0, video.videoHeight || 0];

  /* ---------------------------------------------------------------- Fenster & Overlay */

  function show(on) {
    win.hidden = !on;
    if (on) { resizeOverlay(); redraw(); }
    clearInterval(timer);
    if (on) timer = setInterval(redraw, 400);   // Einblendungen (z. B. Plot-Fortschritt) aktuell halten
  }
  const visible = () => !win.hidden;

  function viewRect() {
    const W = overlay.clientWidth, H = overlay.clientHeight;
    const vw = video.videoWidth || 16, vh = video.videoHeight || 9;
    const s = Math.min(W / vw, H / vh), w = vw * s, h = vh * s;
    return { x: (W - w) / 2, y: (H - h) / 2, w, h };
  }
  function resizeOverlay() {
    const dpr = window.devicePixelRatio || 1;
    overlay.width = Math.max(1, Math.round(overlay.clientWidth * dpr));
    overlay.height = Math.max(1, Math.round(overlay.clientHeight * dpr));
  }

  function redraw() {
    if (!overlay || win.hidden) return;
    const dpr = window.devicePixelRatio || 1;
    octx.setTransform(1, 0, 0, 1, 0, 0);
    octx.clearRect(0, 0, overlay.width, overlay.height);
    octx.setTransform(dpr, 0, 0, dpr, 0, 0);
    if (!running()) {
      octx.fillStyle = '#9aa1ad'; octx.font = '13px system-ui, sans-serif'; octx.textAlign = 'center';
      octx.fillText('Kamera ist aus', overlay.clientWidth / 2, overlay.clientHeight / 2);
      octx.textAlign = 'left';
      return;
    }
    const r = viewRect();
    const S = ([u, v]) => [r.x + u * r.w, r.y + v * r.h];

    // Linien (z. B. erwartete Zeichnung, fehlende Stücke)
    if (cam.lines) {
      let sets = [];
      try { sets = cam.lines() || []; } catch (e) { console.error(e); }
      for (const set of sets) {
        octx.globalAlpha = set.alpha == null ? 0.9 : set.alpha;
        octx.strokeStyle = set.color; octx.lineWidth = set.width || 1.2;
        octx.lineCap = 'round'; octx.lineJoin = 'round';
        octx.beginPath();
        for (const p of set.polys) {
          if (p.length < 2) continue;
          const a = S(p[0]); octx.moveTo(a[0], a[1]);
          for (let k = 1; k < p.length; k++) { const b = S(p[k]); octx.lineTo(b[0], b[1]); }
        }
        octx.stroke();
      }
      octx.globalAlpha = 1;
    }

    // Vierecke
    for (const [name, q] of Object.entries(cam.quads)) {
      if (q && !q.pts && q.drawable && q.visible !== false && q.hint) label(q.hint, r.x + 10, r.y + 22, q.color);
      if (!q || !q.pts || q.visible === false) continue;
      const P = q.pts.map(S);
      octx.strokeStyle = q.color; octx.lineWidth = 2;
      octx.setLineDash(q.editable ? [] : [6, 4]);
      octx.beginPath(); P.forEach((p, i) => i ? octx.lineTo(p[0], p[1]) : octx.moveTo(p[0], p[1])); octx.closePath(); octx.stroke();
      octx.setLineDash([]);
      if (q.edgeLabel) {   // dicke Kante 0→1 (z. B. die Start-Seite des Plotters)
        octx.lineWidth = 5; octx.beginPath(); octx.moveTo(P[0][0], P[0][1]); octx.lineTo(P[1][0], P[1][1]); octx.stroke();
        const mx = (P[0][0] + P[1][0]) / 2, my = (P[0][1] + P[1][1]) / 2;
        octx.fillStyle = q.color; octx.beginPath(); octx.arc(mx, my, 5, 0, Math.PI * 2); octx.fill();
        label(q.edgeLabel, mx + 8, my - 8, q.color);
      }
      if (q.editable) {
        P.forEach((p, i) => {
          octx.fillStyle = '#fff'; octx.strokeStyle = q.color; octx.lineWidth = 2;
          octx.beginPath(); octx.arc(p[0], p[1], 7, 0, Math.PI * 2); octx.fill(); octx.stroke();
          if (q.labels) label(q.labels[i], p[0] + 10, p[1] + 4, q.color);
        });
      }
    }
    const active = Object.values(cam.quads).filter(q => q && q.editable && q.visible !== false && (q.pts || q.drawable));
    overlay.style.pointerEvents = active.length ? 'auto' : 'none';
    overlay.style.cursor = active.some(q => q.drawable) ? 'crosshair' : 'default';
  }
  function label(t, x, y, color) {
    octx.font = '600 12px system-ui, sans-serif';
    const w = octx.measureText(t).width;
    octx.fillStyle = 'rgba(0,0,0,.6)'; octx.fillRect(x - 3, y - 12, w + 6, 16);
    octx.fillStyle = color; octx.fillText(t, x, y);
  }

  // Punkt in (konvexem oder einfachem) Viereck? (Strahlverfahren)
  function inside(poly, [x, y]) {
    let c = false;
    for (let i = 0, j = poly.length - 1; i < poly.length; j = i++) {
      const [xi, yi] = poly[i], [xj, yj] = poly[j];
      if ((yi > y) !== (yj > y) && x < (xj - xi) * (y - yi) / (yj - yi) + xi) c = !c;
    }
    return c;
  }

  function setQuad(name, q) {
    // Während das Viereck gezogen wird, die Punkte nicht von außen überschreiben
    if (q && drag && drag.name === name) { q = Object.assign({}, q); delete q.pts; }
    if (q == null) delete cam.quads[name];
    else cam.quads[name] = Object.assign(cam.quads[name] || {}, q);
    redraw();
  }

  function setupWindow() {
    win = $('camWin'); video = $('camVideo'); overlay = $('camOverlay'); body = win.querySelector('.camwin-body');
    octx = overlay.getContext('2d');
    new ResizeObserver(() => { resizeOverlay(); redraw(); }).observe(body);
    video.addEventListener('loadedmetadata', () => { resizeOverlay(); redraw(); });
    $('camWinClose').addEventListener('click', () => show(false));
    $('camWinSize').addEventListener('click', () => win.classList.toggle('big'));

    // Fenster am Kopf verschieben
    const head = win.querySelector('.camwin-head');
    head.addEventListener('pointerdown', e => {
      if (e.target.closest('button')) return;
      head.setPointerCapture(e.pointerId);
      const box = win.getBoundingClientRect(), par = win.offsetParent.getBoundingClientRect();
      const d = { dx: e.clientX - box.left, dy: e.clientY - box.top, par };
      const move = ev => {
        win.style.left = Math.max(0, Math.min(d.par.width - 60, ev.clientX - d.par.left - d.dx)) + 'px';
        win.style.top = Math.max(0, Math.min(d.par.height - 30, ev.clientY - d.par.top - d.dy)) + 'px';
        win.style.right = 'auto';
      };
      const up = () => { head.removeEventListener('pointermove', move); head.removeEventListener('pointerup', up); };
      head.addEventListener('pointermove', move); head.addEventListener('pointerup', up);
    });

    // Ecken der Vierecke ziehen
    const pos = e => { const b = overlay.getBoundingClientRect(); return [e.clientX - b.left, e.clientY - b.top]; };
    overlay.addEventListener('pointerdown', e => {
      const [x, y] = pos(e), r = viewRect();
      let best = null, bd = 16;
      for (const [name, q] of Object.entries(cam.quads)) {
        if (!q || !q.editable || !q.pts || q.visible === false) continue;
        q.pts.forEach((p, i) => {
          const d = Math.hypot(r.x + p[0] * r.w - x, r.y + p[1] * r.h - y);
          if (d < bd) { bd = d; best = { name, i }; }
        });
      }
      const nrm = [Math.min(1, Math.max(0, (x - r.x) / r.w)), Math.min(1, Math.max(0, (y - r.y) / r.h))];
      if (!best) {
        // Kein Eckpunkt getroffen: in einem aufziehbaren Viereck -> verschieben, sonst neues Rechteck aufziehen
        const entry = Object.entries(cam.quads).find(([, q]) => q && q.drawable && q.editable && q.visible !== false);
        if (!entry) return;
        const [name, q] = entry;
        if (q.pts && inside(q.pts, nrm)) best = { name, mode: 'move', start: nrm, orig: q.pts.map(p => p.slice()) };
        else best = { name, mode: 'rect', start: nrm, orig: q.pts ? q.pts.map(p => p.slice()) : null };
      }
      overlay.setPointerCapture(e.pointerId);
      drag = best;
      e.preventDefault();
    });
    overlay.addEventListener('pointermove', e => {
      if (!drag) return;
      const [x, y] = pos(e), r = viewRect();
      const q = cam.quads[drag.name];
      const p = [Math.min(1, Math.max(0, (x - r.x) / r.w)), Math.min(1, Math.max(0, (y - r.y) / r.h))];
      if (drag.mode === 'move') {
        // ganzes Viereck verschieben, ohne über den Bildrand zu rutschen
        const xs = drag.orig.map(c => c[0]), ys = drag.orig.map(c => c[1]);
        const dx = Math.min(1 - Math.max(...xs), Math.max(-Math.min(...xs), p[0] - drag.start[0]));
        const dy = Math.min(1 - Math.max(...ys), Math.max(-Math.min(...ys), p[1] - drag.start[1]));
        q.pts = drag.orig.map(([u, v]) => [u + dx, v + dy]);
      } else if (drag.mode === 'rect') {
        const [x0, x1] = [Math.min(drag.start[0], p[0]), Math.max(drag.start[0], p[0])];
        const [y0, y1] = [Math.min(drag.start[1], p[1]), Math.max(drag.start[1], p[1])];
        q.pts = [[x0, y0], [x1, y0], [x1, y1], [x0, y1]];
      } else q.pts[drag.i] = p;
      redraw();
    });
    const end = () => {
      if (!drag) return;
      const d = drag, q = cam.quads[d.name]; drag = null;
      if (d.mode === 'rect' && q.pts && (Math.abs(q.pts[2][0] - q.pts[0][0]) < 0.02 || Math.abs(q.pts[2][1] - q.pts[0][1]) < 0.02)) {
        q.pts = d.orig;     // nur geklickt, nicht aufgezogen -> alte Auswahl behalten
        redraw();
        return;
      }
      if (cam.onQuadChange && q.pts) cam.onQuadChange(d.name, q.pts);
    };
    overlay.addEventListener('pointerup', end);
    overlay.addEventListener('pointercancel', end);
  }

  setupWindow();   // Skripte stehen am Ende von <body>, die Elemente existieren bereits

  return {
    supported, running, listDevices, start, stop, grab, grabFresh, size, show, visible, redraw, setQuad,
    solveH, applyH,
    set lines(fn) { cam.lines = fn; redraw(); },
    set onQuadChange(fn) { cam.onQuadChange = fn; },
    get quads() { return cam.quads; },
    get stream() { return stream; },
    get info() { return cam.info; }
  };
})();
