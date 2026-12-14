// Eine-Linie-Porträt und Selfie-Modus (Vollbild für Messe/Stand):
// Pose (Gesichtserkennung, Auslösen beim Lächeln) -> KI rechnet -> Stil wählen -> Plotter zeichnet -> fertig.
(function () {
  const app = PL.app, camera = PL.camera, ki = PL.ki, S = app.S;
  const $ = id => document.getElementById(id);
  const sleep = ms => new Promise(r => setTimeout(r, ms));
  const fmtMin = ms => { const m = Math.round(ms / 60000); return m < 1 ? 'unter 1 min' : `ca. ${m} min`; };

  /* ================================================================ Gemeinsam: Porträt berechnen */

  function updatePortraitControls() {
    const style = $('olStyle').value, lift = style === 'penlift', sketch = style.startsWith('clipasso');
    $('olCut').disabled = lift || sketch;
    $('olFace').disabled = lift || sketch;
    // Die CLIPasso-Skizze hat feste Einstellungen (64 Striche, eine Variante)
    $('olEdge').disabled = sketch;
    $('olCounts').disabled = sketch;
    $('olSmooth').disabled = sketch;
    // Die Verbesserungsschleife gibt es nur für das Porträt mit Stiftheben
    $('olRefine').disabled = !lift;
    $('olMaxMin').disabled = !lift || !$('olRefine').checked;
  }

  // „64 Striche“ bei der Skizze, sonst „2.200 Punkte“
  const amount = v => v.strokes ? `${v.strokes} Striche` : `${v.points.toLocaleString('de')} Punkte`;
  const styleName = v => v.style === 'clipasso' ? (v.start === 'draft' ? 'Porträt + CLIPasso' : 'CLIPasso-Skizze')
    : v.pen_lift ? 'Porträt mit Stiftheben' : 'Eine-Linie-Porträt';

  function params() {
    const box = layout().portrait;
    const widthMm = (box.x1 - box.x0) / S.stepsPerMm;
    const heightMm = (box.y1 - box.y0) / S.stepsPerMm;
    if (Math.min(widthMm, heightMm) < 1) throw new Error('Das Porträtfeld ist zu klein. Bitte Kartengröße und Rand prüfen.');
    const parsed = ($('olCounts').value || '').split(/[,; ]+/).map(Number).filter(n => n >= 100).slice(0, 4);
    const counts = parsed.length ? parsed : [1200, 2200, 3500];
    const style = $('olStyle').value, maxMin = parseFloat($('olMaxMin').value);
    const p = {
      counts,
      cut: parseFloat($('olCut').value), face_weight: parseFloat($('olFace').value), edge: parseFloat($('olEdge').value),
      remove_bg: $('olBg').checked, smooth: $('olSmooth').checked ? 1 : 0, face_crop: true, style,
      // Stiftbreite und Plot-Höhe: Schraffur-Abstände und Vorschau stimmen dann mit dem Papier überein
      pen_mm: S.penWidth, width_mm: widthMm, height_mm: heightMm,
      seed: Math.floor(Math.random() * 1e6)
    };
    if (style === 'penlift' && $('olRefine').checked) {
      // Etwa 15 s Rechenzeit insgesamt, aufgeteilt auf die Varianten; Plotzeit wie in dieser App geschätzt
      Object.assign(p, {
        refine: true, refine_seconds: Math.max(4, 15 / counts.length), max_plot_min: maxMin > 0 ? maxMin : null,
        plotter: Object.assign({ box }, ...['workW', 'workH', 'margin', 'stepsPerMm', 'zDelay', 'msPerStep', 'simultaneous',
          'maxSegment', 'optimize', 'simplify', 'joinTol', 'clipToArea', 'returnHome', 'cmdOverhead', 'yScale', 'invertX', 'invertY']
          .map(k => ({ [k]: S[k] })))
      });
    }
    return p;
  }
  const greeting = () => ($('olGreeting').value || '').trim();

  // Aufteilung der Karte: Porträt links, Gruß rechts (oder Porträt mittig ohne Gruß)
  function layout() {
    const r = app.safeRect();
    if (!greeting()) return { portrait: r, text: null };
    const split = r.x0 + (r.x1 - r.x0) * 0.62, cy = (r.y0 + r.y1) / 2, th = 9 * S.stepsPerMm;
    return { portrait: { x0: r.x0, y0: r.y0, x1: split, y1: r.y1 }, text: { x0: split + 3 * S.stepsPerMm, y0: cy - th, x1: r.x1, y1: cy + th } };
  }

  function cardItems(variant, res, label) {
    const L = layout(), items = [{
      polys: variant.polys, frame: { x: 0, y: 0, w: res.w, h: res.h }, name: label || `Porträt (${amount(variant)})`,
      kind: 'ki', box: L.portrait,
      source: { penLift: !!variant.pen_lift, info: `${styleName(variant)} · ${amount(variant)} · ${Math.round(variant.length_px)} px Linie`, dataURL: res.photo, showRef: false }
    }];
    if (L.text) {
      const tp = app.textPolys(greeting()), bb = PL.geo.bbox(tp);
      items.push({ polys: tp, frame: bb, name: greeting(), kind: 'text', box: L.text, source: { text: greeting(), align: 'center', lineHeight: 1.5 } });
    }
    return items;
  }

  function placeOnCard(variant, res, label) {
    const items = cardItems(variant, res, label);
    if (variant.pen_lift) {
      const box = items[0].box;
      const scale = Math.min((box.x1 - box.x0) / res.w, (box.y1 - box.y0) / res.h);
      const penPx = S.penWidth * S.stepsPerMm / scale;
      if (Math.abs(penPx - variant.pen_px) > 0.001) {
        app.toast('Die Vorschau passt nicht zur Kartengröße oder Stiftbreite. Bitte das Porträt neu berechnen.', true);
        return false;
      }
    }
    return app.setCard(items);
  }

  // onProgress(status) erhält bei der CLIPasso-Skizze etwa sekündlich den Zwischenstand (stage, iter, total, polys, w, h)
  async function compute(dataURL, onProgress) {
    const options = params();
    if (options.style.startsWith('clipasso')) return computeSketch(dataURL, options, onProgress);
    const res = await ki.api('/api/oneline', Object.assign({ image: dataURL }, options));
    if (options.style === 'penlift' && !res.variants.every(v => v.pen_lift)) {
      throw new Error('Bitte den KI-Server auf die Version mit Stiftheben aktualisieren.');
    }
    return res;
  }

  // CLIPasso läuft als Hintergrund-Aufgabe auf dem Server (etwa 1 min auf der Grafikkarte)
  async function computeSketch(dataURL, o, onProgress) {
    const { id } = await ki.api('/api/clipasso', {
      image: dataURL, pen_mm: o.pen_mm, width_mm: o.width_mm, height_mm: o.height_mm, remove_bg: o.remove_bg, seed: o.seed,
      start: o.style === 'clipasso_draft' ? 'draft' : 'saliency'
    });
    K.task = id;
    let iter = -1, misses = 0;
    try {
      for (;;) {
        await sleep(1000);
        let s;
        try { s = await ki.api(`/api/task/${id}?since=${iter}`); misses = 0; }
        catch (e) { if (++misses > 15) throw e; continue; }
        iter = s.iter;
        if (onProgress) onProgress(s);
        if (s.status === 'done') return s.result;
        if (s.status === 'cancelled') throw new Error('Abgebrochen');
        if (s.status === 'error') throw new Error(s.error || 'Fehler');
      }
    } finally { if (K.task === id) K.task = null; }
  }

  // Zwischenstand der Skizze zeichnen (Polylinien im Porträt-Format w x h)
  function drawSketch(canvas, s) {
    if (!s.polys || !s.w) return;
    const x = canvas.getContext('2d'), k = Math.min(canvas.width / s.w, canvas.height / s.h);
    x.fillStyle = '#fff'; x.fillRect(0, 0, canvas.width, canvas.height);
    x.strokeStyle = '#1d2433'; x.lineWidth = 2; x.lineCap = x.lineJoin = 'round';
    x.beginPath();
    for (const p of s.polys) {
      if (p.length < 2) continue;
      x.moveTo(p[0][0] * k, p[0][1] * k);
      for (let i = 1; i < p.length; i++) x.lineTo(p[i][0] * k, p[i][1] * k);
    }
    x.stroke();
  }
  // Was die KI optimiert, als Verlaufskurve: Zielgröße (fällt) und CLIP-Ähnlichkeit (steigt), je auf eigener Skala
  function drawMetric(canvas, m, c) {
    if (!m || !m.history || m.history.length < 2) return;
    const x = canvas.getContext('2d'), W = canvas.width, H = canvas.height, pad = 6, h = m.history;
    const it0 = h[0][0], it1 = Math.max(h[h.length - 1][0], it0 + 1);
    x.clearRect(0, 0, W, H);
    x.strokeStyle = c.axis; x.lineWidth = 1; x.strokeRect(0.5, 0.5, W - 1, H - 1);
    for (const [idx, color] of [[1, c.loss], [2, c.sim]]) {
      const vals = h.map(r => r[idx]), lo = Math.min(...vals), span = (Math.max(...vals) - lo) || 1;
      x.strokeStyle = color; x.lineWidth = 2; x.beginPath();
      h.forEach((r, i) => {
        const px = pad + (W - 2 * pad) * (r[0] - it0) / (it1 - it0), py = pad + (H - 2 * pad) * (1 - (r[idx] - lo) / span);
        i ? x.lineTo(px, py) : x.moveTo(px, py);
      });
      x.stroke();
    }
  }
  const metricHTML = (m, c) => !m ? '' :
    `<span style="color:${c.loss}">●</span> Zielgröße ${m.loss.toFixed(4)} ↓ <small>(Formabweichung ${m.form.toFixed(4)})</small><br>` +
    `<span style="color:${c.sim}">●</span> Ähnlichkeit Skizze ↔ Foto ${(m.sim * 100).toFixed(1).replace('.', ',')} % ↑`;
  const METRIC_HINT = 'So bewertet die KI ihre Skizze: Das Bilderkennungsnetz CLIP vergleicht Skizze und Foto. ' +
    'In jedem Schritt werden alle Striche ein wenig so verschoben, dass die Zielgröße sinkt.';
  const KIOSK_COLORS = { loss: '#5b8cff', sim: '#3ccf7f', axis: 'rgba(255,255,255,.25)' };

  // Fortschrittstext; die Restzeit kommt aus der laufenden Rate (das Laden der Modelle am Anfang zählt nicht mit)
  function sketchProgress() {
    let first = null;
    return s => {
      if (!s.total || !s.iter) return s.stage || 'Skizze wird vorbereitet …';
      if (!first) first = { iter: s.iter, t: s.elapsed };
      const rate = s.iter > first.iter ? (s.iter - first.iter) / Math.max(s.elapsed - first.t, 0.1) : 0;
      const left = rate ? (s.total - s.iter) / rate : null;
      return `${s.stage} ${Math.round(100 * s.iter / s.total)} %` +
        (left == null ? '' : ` · noch ${left < 60 ? 'unter 1 min' : `ca. ${Math.round(left / 60)} min`}`);
    };
  }

  /* ================================================================ Karte im KI-Reiter */

  async function runCard(fromFile) {
    if (!ki.needServer() || app.jobActive()) return;
    const btn = fromFile ? $('btnOlFile') : $('btnOlCam');
    ki.busy(btn, true, 'KI zeichnet …');
    $('olInfo').textContent = 'Porträtvarianten werden gezeichnet …';
    try {
      if (!fromFile) await ki.startCamera();
      const img = fromFile ? await ki.pickFile() : await camera.grabFresh({ maxDim: 2000 });
      const grid = $('olGrid');
      let live = null;
      const sketchText = sketchProgress();
      const res = await compute(img.dataURL, s => {
        // Skizze live mitzeichnen
        if (!live) {
          grid.innerHTML = `<canvas class="ol-live" width="320" height="400"></canvas>
            <div class="ol-metric"><canvas class="ol-chart" width="300" height="90"></canvas><div class="ol-metric-txt"></div>
            <div class="hint">${METRIC_HINT}</div></div>`;
          live = grid.querySelector('.ol-live');
        }
        const cs = getComputedStyle(document.documentElement);
        const colors = { loss: cs.getPropertyValue('--accent').trim() || '#5b8cff', sim: cs.getPropertyValue('--ok').trim() || '#3ccf7f',
          axis: cs.getPropertyValue('--border').trim() || '#888' };
        drawSketch(live, s);
        drawMetric(grid.querySelector('.ol-chart'), s.metrics, colors);
        grid.querySelector('.ol-metric-txt').innerHTML = metricHTML(s.metrics, colors);
        $('olInfo').textContent = 'CLIPasso: ' + sketchText(s);
      });
      grid.innerHTML = res.variants.map((v, i) => `<button data-i="${i}" title="Auf die Karte legen"><img src="${v.preview}" alt="Variante ${i + 1}">
        <span>${amount(v)} · ${fmtMin(app.estimateCard(cardItems(v, res)))}</span></button>`).join('');
      grid.querySelectorAll('button').forEach(b => b.addEventListener('click', () => {
        if (placeOnCard(res.variants[+b.dataset.i], res)) {
          grid.querySelectorAll('button').forEach(x => x.classList.toggle('picked', x === b));
          $('olInfo').textContent = 'Liegt auf der Karte. Mit „Start“ rechts plotten.';
        }
      }));
      $('olInfo').textContent = `${res.face ? 'Gesicht erkannt' : 'Kein Gesicht erkannt – ganzes Bild verwendet'} · ${(res.ms / 1000).toFixed(1).replace('.', ',')} s auf der GPU. Variante anklicken.`;
    } catch (e) { app.toast('Porträt: ' + e.message, true); $('olInfo').textContent = ''; $('olGrid').innerHTML = ''; }
    finally { ki.busy(btn, false); }
  }

  /* ================================================================ Selfie-Modus */

  const K = { step: null, faceTimer: null, ratios: [], smileHits: 0, counting: false, res: null, variant: null, plotTimer: null, upload: null, task: null };

  function buildKiosk() {
    const el = document.createElement('div');
    el.className = 'kiosk'; el.id = 'kiosk'; el.hidden = true;
    el.innerHTML = `
      <header class="k-top">
        <div class="k-brand"><svg viewBox="0 0 32 32" width="30" height="30"><rect width="32" height="32" rx="8" fill="#5b8cff"/><path d="M7 23 C11 9 15 9 17 16 S23 23 25 9" stroke="#fff" stroke-width="3" fill="none" stroke-linecap="round"/></svg>
          <span>Dein <b>KI-Porträt</b></span></div>
        <ol class="k-steps"><li data-s="pose">Foto</li><li data-s="choose">Stil</li><li data-s="plot">Zeichnen</li></ol>
        <div class="k-top-r"><button class="k-icon" id="kFull" title="Vollbild">⛶</button><button class="k-icon" id="kExit" title="Selfie-Modus beenden (Esc)">✕</button></div>
      </header>

      <section class="k-step" data-step="pose">
        <div class="k-pose-row">
          <div class="k-stage"><video id="kVideo" playsinline muted></video><canvas id="kOverlay"></canvas>
            <div class="k-count" id="kCount"></div><div class="k-flash" id="kFlash"></div></div>
          <aside class="k-inbox" id="kInbox" hidden>
            <div class="k-qr"><img id="kQr" alt="QR-Code zur Upload-Seite"><span>Kein Platz vor der Kamera?<br><b>Selfie vom Handy schicken</b></span></div>
            <h3>Vom Handy <span id="kInboxN"></span></h3>
            <div class="k-inbox-list" id="kInboxList"></div>
          </aside>
        </div>
        <div class="k-msg" id="kMsg">Kamera startet …</div>
        <div class="k-actions">
          <button class="kbtn primary" id="kShot">📸 Foto jetzt</button>
          <label class="k-chk"><input type="checkbox" id="kAuto" checked> automatisch beim Lächeln</label>
        </div>
      </section>

      <section class="k-step" data-step="think">
        <div class="k-think">
          <img id="kThinkImg" alt="">
          <div><h2>Die KI zeichnet dein Porträt …</h2>
            <ul class="k-pipe" id="kPipe">
              <li>Gesicht finden</li><li>Hintergrund entfernen</li><li>Konturen erkennen (KI-Linien)</li>
              <li>Schatten zeichnen</li><li>Stiftwege planen</li>
            </ul>
            <div class="k-live" id="kLive" hidden>
              <canvas class="k-sketch" id="kSketch" width="320" height="400"></canvas>
              <div class="k-metric"><canvas id="kChart" width="320" height="110"></canvas>
                <div class="k-metric-txt" id="kMetricTxt"></div><div class="k-metric-hint" id="kMetricHint"></div></div>
            </div>
            <div class="k-sub" id="kThinkInfo"></div></div>
        </div>
      </section>

      <section class="k-step" data-step="choose">
        <h2 class="k-h">Wähle dein Porträt</h2>
        <div class="k-variants" id="kVariants"></div>
        <div class="k-actions"><button class="kbtn" id="kRetake">↺ Neues Foto</button></div>
      </section>

      <section class="k-step" data-step="plot">
        <div class="k-plot"><canvas id="kPlot" width="800" height="1000"></canvas>
          <div class="k-plot-side">
            <h2 id="kPlotTitle">Bereit zum Zeichnen</h2>
            <div class="k-big" id="kPlotTime"></div>
            <div class="k-progress"><div id="kBar"></div></div>
            <div class="k-sub" id="kPlotInfo"></div>
            <div class="k-actions col">
              <button class="kbtn primary" id="kStart">✏️ Jetzt zeichnen</button>
              <button class="kbtn" id="kEditor" title="Selfie-Modus verlassen; die Karte liegt im Editor, gezeichnet wird erst auf Wunsch">🖼 Im Editor ansehen</button>
              <button class="kbtn" id="kBack">← Anderes Porträt</button>
              <button class="kbtn danger" id="kStop" hidden>■ Stopp</button>
            </div>
          </div>
        </div>
      </section>

      <section class="k-step" data-step="done">
        <div class="k-done"><div class="k-emoji">🎉</div><h2>Fertig!</h2><p id="kDoneText">Dein Porträt ist fertig. Nimm deine Postkarte mit!</p>
          <div class="k-done-row">
            <div class="k-copy" id="kCopy" hidden><img id="kCopyQr" alt="QR-Code zur digitalen Kopie"><span>Scan für deine<br><b>digitale Kopie</b></span></div>
            <div class="k-rate"><p>Wie gefällt dir dein Porträt?</p><div class="k-stars" id="kStars"></div><div class="k-sub" id="kRateMsg"></div></div>
          </div>
          <button class="kbtn primary" id="kNext">Nächste Person</button></div>
      </section>`;
    document.body.appendChild(el);

    $('kExit').addEventListener('click', close);
    $('kFull').addEventListener('click', () => { document.fullscreenElement ? document.exitFullscreen() : el.requestFullscreen().catch(() => {}); });
    $('kShot').addEventListener('click', () => countdown(true));
    $('kRetake').addEventListener('click', () => go('pose'));
    $('kBack').addEventListener('click', () => { if (!app.jobActive()) go('choose'); });
    $('kNext').addEventListener('click', () => go('pose'));
    $('kStart').addEventListener('click', startPlot);
    $('kEditor').addEventListener('click', showInEditor);
    $('kStop').addEventListener('click', () => { const b = document.getElementById('btnStop'); if (b && !b.disabled) b.click(); });
    window.addEventListener('keydown', e => {
      if (el.hidden) return;
      if (e.key === 'Escape' && !document.fullscreenElement) close();
      if (e.key === ' ' && K.step === 'pose') { e.preventDefault(); countdown(true); }
    });
  }

  function go(step) {
    K.step = step;
    document.querySelectorAll('#kiosk .k-step').forEach(s => s.classList.toggle('on', s.dataset.step === step));
    const order = ['pose', 'choose', 'plot'];
    const cur = step === 'think' ? 0 : step === 'done' ? 3 : order.indexOf(step);
    document.querySelectorAll('#kiosk .k-steps li').forEach((li, i) => { li.classList.toggle('on', i === cur); li.classList.toggle('done', i < cur); });
    clearInterval(K.faceTimer); K.faceTimer = null;
    if (step === 'pose') { K.ratios = []; K.smileHits = 0; K.counting = false; $('kCount').textContent = ''; faceLoop(); }
    if (step === 'plot') showPlot();
  }

  async function open() {
    if (!ki.needServer()) return;
    const el = $('kiosk');
    el.hidden = false;
    go('pose');
    try {
      await ki.startCamera();
      const v = $('kVideo');
      if (camera.stream && v.srcObject !== camera.stream) {
        v.srcObject = camera.stream;
        // play() kann ohne Bildquelle hängen bleiben -> nicht darauf warten
        v.play().catch(() => {});
      }
    } catch (e) { $('kMsg').textContent = 'Kamera konnte nicht gestartet werden: ' + e.message; }
  }
  function close() {
    // Laufende CLIPasso-Skizze abbrechen, sonst rechnet der Server minutenlang weiter
    if (K.task) ki.api(`/api/task/${K.task}/cancel`, {}).catch(() => {});
    clearInterval(K.faceTimer); K.faceTimer = null;
    clearInterval(K.plotTimer); K.plotTimer = null;
    if (document.fullscreenElement) document.exitFullscreen().catch(() => {});
    $('kiosk').hidden = true;
    $('kVideo').srcObject = null;
  }

  // ---- Pose: Gesicht live erkennen, beim Lächeln auslösen

  function coverRect(canvas, vw, vh) {
    const W = canvas.clientWidth, H = canvas.clientHeight, s = Math.max(W / vw, H / vh);
    return { x: (W - vw * s) / 2, y: (H - vh * s) / 2, w: vw * s, h: vh * s };
  }

  function faceLoop() {
    let busy = false;
    K.faceTimer = setInterval(async () => {
      if (busy || K.step !== 'pose' || !camera.running()) return;
      busy = true;
      try {
        const g = camera.grab({ maxDim: 480, quality: 0.7 });
        const r = await ki.api('/api/face', { image: g.dataURL });
        if (K.step === 'pose') onFaces(r.faces || []);
      } catch (e) { /* einzelne Aussetzer ignorieren */ }
      finally { busy = false; }
    }, 220);
  }

  function onFaces(faces) {
    const c = $('kOverlay'), dpr = window.devicePixelRatio || 1;
    c.width = c.clientWidth * dpr; c.height = c.clientHeight * dpr;
    const x = c.getContext('2d');
    x.setTransform(dpr, 0, 0, dpr, 0, 0);
    const [vw, vh] = camera.size();
    const R = coverRect(c, vw || 16, vh || 9);
    // Leitlinie: Oval in der Mitte
    x.strokeStyle = 'rgba(255,255,255,.35)'; x.lineWidth = 3; x.setLineDash([10, 10]);
    x.beginPath(); x.ellipse(c.clientWidth / 2, c.clientHeight * 0.45, c.clientHeight * 0.2, c.clientHeight * 0.27, 0, 0, Math.PI * 2); x.stroke();
    x.setLineDash([]);
    const f = faces[0];
    let msg, good = false;
    if (!f) { msg = 'Stell dich vor die Kamera 👋'; K.ratios = []; K.smileHits = 0; }
    else {
      const big = f.h > 0.15, centered = Math.abs(f.x + f.w / 2 - 0.5) < 0.22;
      good = big && centered;
      msg = !big ? 'Komm etwas näher 🙂' : !centered ? 'Etwas mehr in die Mitte' : 'Super! Jetzt lächeln 😄';
      // Lächeln: Mundbreite / Augenabstand gegenüber dem Ruhewert dieser Person
      K.ratios.push(f.mouth_ratio);
      if (K.ratios.length > 40) K.ratios.shift();
      const sorted = K.ratios.slice().sort((a, b) => a - b);
      const base = sorted[Math.floor(sorted.length * 0.25)];
      const smiling = K.ratios.length >= 6 && f.mouth_ratio > base * 1.1;
      K.smileHits = smiling && good ? K.smileHits + 1 : 0;
      if (smiling && good) msg = 'Schönes Lächeln! 📸';
      const bx = R.x + f.x * R.w, by = R.y + f.y * R.h, bw = f.w * R.w, bh = f.h * R.h;
      x.strokeStyle = good ? (smiling ? '#3ccf7f' : '#5b8cff') : '#f0b032'; x.lineWidth = 4;
      const rr = 18;
      x.beginPath(); x.roundRect ? x.roundRect(bx, by, bw, bh, rr) : x.rect(bx, by, bw, bh); x.stroke();
      if (K.smileHits >= 2 && $('kAuto').checked) countdown(false);
    }
    if (!K.counting) $('kMsg').textContent = msg;
  }

  async function countdown(manual) {
    if (K.counting || K.step !== 'pose') return;
    K.counting = true;
    for (const n of [3, 2, 1]) {
      $('kCount').textContent = n; $('kCount').classList.remove('pop'); void $('kCount').offsetWidth; $('kCount').classList.add('pop');
      $('kMsg').textContent = manual ? 'Gleich geht’s los …' : 'Bleib so! 😄';
      await sleep(800);
      if (K.step !== 'pose') { K.counting = false; return; }
    }
    $('kCount').textContent = '';
    $('kFlash').classList.remove('go'); void $('kFlash').offsetWidth; $('kFlash').classList.add('go');
    let img;
    try { img = camera.grab({ maxDim: 2000, quality: 0.92 }); }
    catch (e) { $('kMsg').textContent = e.message; K.counting = false; return; }
    K.counting = false;
    think(img.dataURL, null);
  }

  // ---- KI rechnet

  async function think(dataURL, upload) {
    K.upload = upload || null;
    go('think');
    $('kThinkImg').src = dataURL;
    const items = [...document.querySelectorAll('#kPipe li')];
    items.forEach(li => li.className = '');
    let k = 0;
    const anim = setInterval(() => { if (k < items.length) { items.forEach((li, i) => li.className = i < k ? 'done' : i === k ? 'on' : ''); k++; } }, 450);
    const sk = $('kSketch');
    $('kLive').hidden = true; $('kThinkInfo').textContent = ''; $('kPipe').hidden = false;
    $('kMetricHint').textContent = METRIC_HINT;
    const sketchText = sketchProgress();
    try {
      const res = await compute(dataURL, st => {
        // CLIPasso: die Skizze entsteht live auf dem Bildschirm
        if (K.step !== 'think') return;
        $('kLive').hidden = false;
        $('kPipe').hidden = true;                 // die Schritte des Stiftheben-Porträts passen hier nicht
        drawSketch(sk, st);
        drawMetric($('kChart'), st.metrics, KIOSK_COLORS);
        $('kMetricTxt').innerHTML = metricHTML(st.metrics, KIOSK_COLORS);
        $('kThinkInfo').textContent = sketchText(st);
      });
      clearInterval(anim);
      items.forEach(li => li.className = 'done');
      await sleep(300);
      if (!res.face) app.toast('Kein Gesicht erkannt – das ganze Bild wurde verwendet');
      K.res = res;
      showVariants(res);
    } catch (e) {
      clearInterval(anim);
      app.toast('Porträt fehlgeschlagen: ' + e.message, true);
      go('pose');
      $('kMsg').textContent = 'Das hat nicht geklappt – bitte noch einmal: ' + e.message;
    }
  }

  // ---- Stil wählen

  function showVariants(res) {
    const names = ['Schnell', 'Ausgewogen', 'Detailreich', 'Maximal'];
    $('kVariants').innerHTML = res.variants.map((v, i) => `
      <button class="k-var" data-i="${i}">
        <img src="${v.preview}" alt="Variante ${i + 1}">
        <b>${names[i] || 'Variante ' + (i + 1)}</b>
        <span>${amount(v)} · ${fmtMin(app.estimateCard(cardItems(v, res)))} zeichnen</span>
      </button>`).join('');
    $('kVariants').querySelectorAll('.k-var').forEach(b => b.addEventListener('click', () => {
      const v = res.variants[+b.dataset.i];
      if (app.jobActive()) { app.toast('Der Plotter zeichnet gerade noch', true); return; }
      const label = K.upload ? `Nr. ${K.upload.code}${K.upload.name ? ' ' + K.upload.name : ''}` : `Selfie (${amount(v)})`;
      K.variantName = names[+b.dataset.i] || '';
      if (placeOnCard(v, res, label)) { K.variant = v; go('plot'); }
    }));
    go('choose');
  }

  // ---- Zeichnen

  function drawPlotCanvas(frac) {
    const c = $('kPlot'), x = c.getContext('2d');
    const result = app.state.result;
    if (!result) return;
    const s = 0.94 * Math.min(c.width / S.workW, c.height / S.workH);
    const ox = c.width / 2, oy = (c.height - S.workH * s) / 2;
    x.fillStyle = '#fbfaf6'; x.fillRect(0, 0, c.width, c.height);
    x.lineCap = 'round'; x.lineJoin = 'round';
    function draw(paths, color) {
      x.strokeStyle = color; x.lineWidth = Math.max(1, S.penWidth * S.stepsPerMm * s);
      x.beginPath();
      for (const p of paths) {
        x.moveTo(ox + p[0][0] * s, oy + p[0][1] * s);
        for (let i = 1; i < p.length; i++) x.lineTo(ox + p[i][0] * s, oy + p[i][1] * s);
      }
      x.stroke();
    }
    draw(result.polys, frac > 0 ? '#d9d6ce' : '#1d2433');
    if (frac > 0) {
      const n = Math.round(frac * result.cmds.length);
      draw(app.drawnPolys(result.cmds, n), '#1d2433');
      if (n > 0 && n < result.cmds.length) {
        const pos = result.cmds[n - 1];
        x.fillStyle = '#5b8cff'; x.beginPath(); x.arc(ox + pos.x * s, oy + pos.y * s, 7, 0, Math.PI * 2); x.fill();
      }
    }
  }

  function showPlot() {
    drawPlotCanvas(0);
    const st = app.state.result && app.state.result.stats;
    $('kPlotTitle').textContent = 'Bereit zum Zeichnen';
    $('kPlotTime').textContent = st ? fmtMin(st.ms) : '';
    $('kBar').style.width = '0';
    $('kPlotInfo').textContent = app.isConnected() ? 'Plotter ist verbunden. Karte eingelegt, Stift am Startpunkt?' : 'Der Plotter ist noch nicht verbunden – „Jetzt zeichnen“ verbindet ihn.';
    $('kStart').hidden = false; $('kStart').disabled = false; $('kBack').hidden = false; $('kEditor').hidden = false; $('kStop').hidden = true;
  }

  // Karte nicht zeichnen, sondern im Haupteditor ansehen und bei Bedarf bearbeiten
  function showInEditor() {
    if (app.jobActive()) return;
    close();
    app.showTab('obj');
    app.requestDraw();
    app.toast('Die Postkarte liegt im Editor. Zeichnen über „Start“, zurück mit „Selfie-Modus“.');
  }

  async function startPlot() {
    if (app.jobActive()) return;
    try {
      if (!app.isConnected()) {
        $('kPlotInfo').textContent = 'Plotter auswählen …';
        await app.connect();
        if (!app.isConnected()) { $('kPlotInfo').textContent = 'Nicht verbunden. Bitte erneut versuchen.'; return; }
      }
    } catch (e) { $('kPlotInfo').textContent = 'Verbindung fehlgeschlagen: ' + e.message; return; }
    $('kStart').hidden = true; $('kBack').hidden = true; $('kEditor').hidden = true; $('kStop').hidden = false;
    $('kPlotTitle').textContent = K.upload ? `Nr. ${K.upload.code} wird gezeichnet …` : 'Der Plotter zeichnet …';
    if (K.upload) cloudStatus(K.upload.id, 'arbeit');
    app.startPlot();
    clearInterval(K.plotTimer);
    let seenRunning = false;
    K.plotTimer = setInterval(() => {
      const j = app.state.job;
      if (!j) return;
      if (j.running) {
        seenRunning = true;
        const frac = j.total ? j.index / j.total : 0;
        drawPlotCanvas(frac);
        $('kBar').style.width = (frac * 100).toFixed(1) + '%';
        const el = performance.now() - j.t0 - j.pausedMs, rem = Math.max(0, j.totalMs - j.doneMs);
        const fac = j.doneMs > 8000 ? Math.min(4, Math.max(0.25, el / j.doneMs)) : 1;
        $('kPlotTime').textContent = `${Math.floor(frac * 100)} %`;
        $('kPlotInfo').textContent = j.paused ? 'Pausiert' : `noch ${fmtMin(rem * fac)}`;
      } else if (seenRunning) {
        clearInterval(K.plotTimer); K.plotTimer = null;
        if (j.finished) {
          drawPlotCanvas(1);
          const up = K.upload;
          shareDrawing(up);
          if (up) { cloudStatus(up.id, 'fertig'); K.upload = null; refreshInbox(); }
          setupRating();
          $('kDoneText').textContent = up ? `Porträt Nr. ${up.code}${up.name ? ' für ' + up.name : ''} ist fertig – bitte am Stand abholen.`
            : 'Dein Porträt ist fertig. Nimm deine Postkarte mit!';
          if (!$('kiosk').hidden) go('done');
        }
        else { $('kPlotTitle').textContent = 'Gestoppt'; $('kPlotInfo').textContent = 'Der Plot wurde angehalten.'; $('kStart').hidden = false; $('kBack').hidden = false; $('kEditor').hidden = false; $('kStop').hidden = true; }
      }
    }, 300);
  }

  /* ================================================================ Digitale Kopie & Bewertung */

  // Nur die Linien als SVG (kein Foto) – in Stiftbreite, so wie geplottet
  function drawingSVG(v, res) {
    const d = v.polys.map(p => 'M' + p.map(([x, y]) => `${x.toFixed(1)} ${y.toFixed(1)}`).join('L')).join('');
    const pen = (v.pen_px || 2).toFixed(2);
    return `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 ${res.w} ${res.h}" width="${res.w * 2}" height="${res.h * 2}">` +
      `<rect width="100%" height="100%" fill="#fff"/><path d="${d}" fill="none" stroke="#1d2433" stroke-width="${pen}" stroke-linecap="round" stroke-linejoin="round"/></svg>`;
  }

  async function shareDrawing(up) {
    $('kCopy').hidden = true;
    if (!cloudOn() || !K.variant || !K.res) return;
    const svg = drawingSVG(K.variant, K.res), style = `${$('olStyle').value}/${K.variantName || ''}`;
    try {
      if (up) await cloudApi(`/api/item/${up.id}/drawing`, 'POST', { svg, style });     // erscheint auf dem Handy des Besuchers
      else {
        const r = await cloudApi('/api/drawing', 'POST', { svg, style });                 // QR-Code am Stand
        $('kCopyQr').src = `${cloudBase()}/qr.svg?path=${encodeURIComponent(r.path)}`;
        $('kCopy').hidden = false;
      }
    } catch (e) { app.log('Digitale Kopie: ' + e.message, 'warn'); }
  }

  function setupRating() {
    const box = $('kStars');
    box.innerHTML = '';
    $('kRateMsg').textContent = '';
    for (let i = 1; i <= 5; i++) {
      const b = document.createElement('button');
      b.textContent = '★'; b.className = 'k-star';
      b.addEventListener('click', async () => {
        [...box.children].forEach((x, k) => { x.classList.toggle('on', k < i); x.disabled = true; });
        $('kRateMsg').textContent = 'Danke! 💙';
        const rec = { stars: i, style: $('olStyle').value, variant: K.variantName || '' };
        if (cloudOn()) cloudApi('/api/rating', 'POST', rec).catch(() => saveLocalRating(rec));
        else saveLocalRating(rec);
      });
      box.appendChild(b);
    }
  }
  function saveLocalRating(rec) {
    try {
      const all = JSON.parse(localStorage.getItem('plotlet.ratings') || '[]');
      all.push(Object.assign({ time: Date.now() }, rec));
      localStorage.setItem('plotlet.ratings', JSON.stringify(all));
    } catch (e) {}
  }
  async function downloadRatings() {
    const save = (text, name) => {
      const a = document.createElement('a');
      a.href = URL.createObjectURL(new Blob([text], { type: 'text/csv' })); a.download = name; a.click();
      setTimeout(() => URL.revokeObjectURL(a.href), 2000);
    };
    if (cloudOn()) {
      try {
        const r = await fetch(`${cloudBase()}/api/ratings.csv`, { headers: { 'X-Token': $('cloudToken').value.trim() } });
        if (!r.ok) throw new Error('Fehler ' + r.status);
        save(await r.text(), 'bewertungen.csv');
      } catch (e) { app.toast('Bewertungen: ' + e.message, true); }
    }
    let local = [];
    try { local = JSON.parse(localStorage.getItem('plotlet.ratings') || '[]'); } catch (e) {}
    if (local.length) save('\ufeffzeit;sterne;quelle;stil;variante\n' + local.map(r => `${new Date(r.time).toLocaleString('de')};${r.stars};kiosk-lokal;${r.style};${r.variant}`).join('\n'), 'bewertungen-lokal.csv');
    if (!cloudOn() && !local.length) app.toast('Noch keine Bewertungen');
  }

  /* ================================================================ Eingang: Fotos von der Upload-Website */

  const cloudBase = () => ($('cloudUrl').value || '').trim().replace(/\/+$/, '');
  const cloudOn = () => !!(cloudBase() && ($('cloudToken').value || '').trim());
  async function cloudApi(path, method, body) {
    const r = await fetch(cloudBase() + path, {
      method: method || 'GET', cache: 'no-store',
      headers: Object.assign({ 'X-Token': $('cloudToken').value.trim() }, body ? { 'Content-Type': 'application/json' } : {}),
      body: body ? JSON.stringify(body) : undefined
    });
    const j = await r.json().catch(() => ({}));
    if (!r.ok) throw new Error(j.detail || `Fehler ${r.status}`);
    return j;
  }
  function cloudStatus(id, status) {
    cloudApi(`/api/item/${id}/status`, 'POST', { status }).catch(e => app.log('Website-Status: ' + e.message, 'warn'));
  }

  let inbox = [], inboxTimer = null, inboxBusy = false;
  const thumbs = new Map();       // id -> Objekt-URL; jedes Vorschaubild wird nur einmal geladen
  async function loadThumbs() {
    const missing = inbox.filter(i => i.status !== 'fertig' && !thumbs.has(i.id));
    for (const i of missing) {
      thumbs.set(i.id, null);
      try {
        const r = await fetch(`${cloudBase()}/api/thumb/${i.id}`, { headers: { 'X-Token': $('cloudToken').value.trim() } });
        if (r.ok) thumbs.set(i.id, URL.createObjectURL(await r.blob()));
      } catch (e) { thumbs.delete(i.id); }
    }
    if (missing.length) renderInbox();
  }
  const ago = t => { const m = Math.round((Date.now() / 1000 - t) / 60); return m < 1 ? 'gerade eben' : m < 60 ? `vor ${m} min` : `vor ${Math.floor(m / 60)} h`; };
  const STATUS = { neu: 'neu', arbeit: 'in Arbeit', fertig: 'fertig' };

  async function refreshInbox() {
    if (inboxBusy) return;
    if (!cloudOn()) {
      inbox = []; $('inboxInfo').textContent = 'Noch nicht eingerichtet: Website-Adresse und Betreiber-Schlüssel eintragen.';
      renderInbox(); return;
    }
    inboxBusy = true;
    try {
      const r = await cloudApi('/api/inbox');
      inbox = (r.items || []).map(i => Object.assign(i, { thumb: thumbs.get(i.id) || null }));
      const open = inbox.filter(i => i.status !== 'fertig').length;
      $('inboxInfo').textContent = `Verbunden · ${open} offen · ${inbox.length - open} fertig`;
    } catch (e) {
      $('inboxInfo').textContent = 'Website nicht erreichbar: ' + e.message;
    } finally { inboxBusy = false; renderInbox(); loadThumbs(); }
  }

  function renderInbox() {
    inbox.forEach(i => { i.thumb = thumbs.get(i.id) || null; });
    const open = inbox.filter(i => i.status !== 'fertig');
    $('inboxN').textContent = open.length ? open.length : '';
    $('kInboxN').textContent = open.length ? `(${open.length})` : '';
    const esc = app.esc;
    // Karte im KI-Reiter: alle Einträge mit Aktionen
    $('inboxList').innerHTML = inbox.map(i => `
      <div class="inbox-item ${i.status}" data-id="${i.id}">
        ${i.thumb ? `<img src="${i.thumb}" alt="">` : '<div class="inbox-ph">✓</div>'}
        <div class="inbox-meta"><b>Nr. ${esc(i.code)}</b> ${esc(i.name || '')}<small>${ago(i.created)} · ${STATUS[i.status] || i.status}</small></div>
        ${i.status !== 'fertig' ? `<button class="btn sm primary" data-act="draw">Zeichnen</button>` : ''}
        <button class="btn sm ghost" data-act="del" title="Löschen">🗑</button>
      </div>`).join('');
    $('inboxList').querySelectorAll('.inbox-item').forEach(el => {
      const item = inbox.find(i => i.id === el.dataset.id);
      el.querySelectorAll('[data-act]').forEach(b => b.addEventListener('click', () => b.dataset.act === 'draw' ? fromUpload(item) : removeUpload(item)));
    });
    // Selfie-Modus: nur offene Fotos, groß antippbar
    $('kInbox').hidden = !cloudOn();
    if (cloudOn() && !$('kQr').src) $('kQr').src = cloudBase() + '/qr.svg';
    $('kInboxList').innerHTML = open.length ? open.map(i => `
      <button class="k-up ${i.status}" data-id="${i.id}">${i.thumb ? `<img src="${i.thumb}" alt="">` : ''}
        <span><b>Nr. ${esc(i.code)}</b>${i.name ? esc(i.name) : ''}<small>${i.status === 'arbeit' ? 'in Arbeit' : ago(i.created)}</small></span></button>`).join('')
      : '<div class="k-empty">Noch keine Fotos.<br>QR-Code scannen und Selfie schicken!</div>';
    $('kInboxList').querySelectorAll('.k-up').forEach(b => b.addEventListener('click', () => fromUpload(inbox.find(i => i.id === b.dataset.id))));
  }

  async function fromUpload(item) {
    if (!item) return;
    if (!ki.needServer()) return;
    if (app.jobActive()) { app.toast('Der Plotter zeichnet gerade noch', true); return; }
    try {
      const r = await cloudApi(`/api/item/${item.id}`);
      if ($('kiosk').hidden) await open();
      think(r.image, item);
    } catch (e) { app.toast('Foto konnte nicht geladen werden: ' + e.message, true); refreshInbox(); }
  }

  async function removeUpload(item) {
    if (!item || !confirm(`Foto Nr. ${item.code} löschen?`)) return;
    try { await cloudApi(`/api/item/${item.id}`, 'DELETE'); } catch (e) { app.toast(e.message, true); }
    refreshInbox();
  }

  function setupInbox() {
    $('btnRatings').addEventListener('click', downloadRatings);
    ['cloudUrl', 'cloudToken'].forEach(id => $(id).addEventListener('change', () => { $('kQr').removeAttribute('src'); refreshInbox(); }));
    refreshInbox();
    inboxTimer = setInterval(refreshInbox, 5000);
  }

  /* ================================================================ Start */

  $('olStyle').addEventListener('change', updatePortraitControls);
  $('olRefine').addEventListener('change', updatePortraitControls);
  updatePortraitControls();
  buildKiosk();
  $('btnKiosk').addEventListener('click', open);
  $('btnKioskTop').addEventListener('click', open);
  $('btnOlCam').addEventListener('click', () => runCard(false));
  $('btnOlFile').addEventListener('click', () => runCard(true));
  setupInbox();
  PL.kiosk = { open, close, fromUpload, refreshInbox, cloudOn, cloudApi, cloudBase, params, layout,
    get job() { return { res: K.res, variant: K.variant, upload: K.upload, step: K.step }; } };
})();
