// KI-Funktionen: Scannen (2D), Modell zeichnen, CLIPDraw und Zuschauen & Korrigieren.
// Die Rechenarbeit macht der KI-Server (ki/server.py, Start mit start-ki.bat) auf der Grafikkarte.
(function () {
  const app = PL.app, camera = PL.camera, S = app.S;
  const $ = id => document.getElementById(id);
  const sleep = ms => new Promise(r => setTimeout(r, ms));
  const log = (m, c) => app.log(m, c), toast = (m, e) => app.toast(m, e);
  const fmt = (v, d = 1) => Number(v).toFixed(d).replace('.', ',');

  const store = {
    get(k, d) { try { const v = localStorage.getItem(k); return v == null ? d : JSON.parse(v); } catch (e) { return d; } },
    set(k, v) { try { localStorage.setItem(k, JSON.stringify(v)); } catch (e) {} }
  };

  const ki = {
    server: null,          // Antwort von /api/status oder null
    active: null,          // zuletzt geöffnete Karte: scan | model | clip | watch
    sel: store.get('plotlet.ki.sel', null),          // Auswahl-Viereck im Kamerabild (normiert)
    calib: store.get('plotlet.ki.calib', null),      // Ecken des Arbeitsbereichs im Kamerabild
    missing: [],           // zuletzt gefundene fehlende Linien (Schritte)
    mainPolys: null,       // gezeichnete Linien des letzten Haupt-Auftrags
    extra: [],             // seitdem nachgezeichnete Stücke
    drifts: [],            // in diesem Auftrag erkannte Versätze (mm) – verschoben gezeichnete Linien gelten nicht als fehlend
    passes: 0,
    clip: null
  };

  /* ================================================================ Server */

  // Haupt-Server (z. B. PC zu Hause) und Reserve: die KI dieses Geräts (gleiche Adresse wie die Seite)
  const primary = () => ($('kiUrl').value || '').trim().replace(/\/+$/, '');
  const fallbackOn = () => !!primary() && $('kiFallback').checked;
  const base = () => (ki.useFallback ? '' : primary());
  // Zugangsschlüssel, wenn der KI-Server auf einem anderen PC läuft (z. B. zu Hause, Laptop am Stand)
  const auth = () => { const t = ($('kiToken').value || '').trim(); return t && !ki.useFallback ? { 'X-Plotlet-Token': t } : {}; };
  async function api(path, body) {
    let r;
    try {
      r = await fetch(base() + path, body === undefined ? { headers: auth() } : {
        method: 'POST', headers: Object.assign({ 'Content-Type': 'application/json' }, auth()), body: JSON.stringify(body)
      });
    } catch (e) { if (ki.server) { ki.server = null; checkServer(); } throw new Error('KI-Server nicht erreichbar'); }
    if (!r.ok) {
      let msg = `Fehler ${r.status}`;
      try { const j = await r.json(); if (j.detail) msg = typeof j.detail === 'string' ? j.detail : JSON.stringify(j.detail); } catch (e) {}
      if (r.status === 404 && path === '/api/status') msg = 'nicht gefunden';
      throw new Error(msg);
    }
    return r.json();
  }

  async function probe(url, headers) {
    const ctl = new AbortController(), to = setTimeout(() => ctl.abort(), 8000);
    let r;
    try { r = await fetch(url + '/api/status', { signal: ctl.signal, cache: 'no-store', headers }); }
    finally { clearTimeout(to); }
    if (!r.ok) throw new Error(r.status === 404 ? 'Diese Seite läuft ohne KI-Server (start.bat statt start-ki.bat?)'
      : r.status === 401 ? 'Zugangsschlüssel fehlt oder ist falsch (unten unter „KI-Server“ eintragen)' : 'Fehler ' + r.status);
    return r.json();
  }

  // Sucht den KI-Server; solange er nicht antwortet, alle 3 s erneut (z. B. während start-ki.bat noch PyTorch lädt).
  // Ist ein entfernter Server eingetragen und nicht erreichbar, springt die KI dieses Geräts ein (Notfall-Modus).
  let retryTimer = null, retries = 0;
  async function checkServer() {
    const el = $('kiStatus');
    clearTimeout(retryTimer);
    try {
      let s, fallback = false;
      try {
        const t = ($('kiToken').value || '').trim();
        s = await probe(primary(), t ? { 'X-Plotlet-Token': t } : {});
      } catch (e) {
        if (!fallbackOn()) throw e;
        try { s = await probe('', {}); fallback = true; }
        catch (e2) { throw e; }
      }
      if (fallback && !ki.useFallback) { log('Haupt-KI nicht erreichbar – Notfall-Modus: rechnet auf diesem Gerät.', 'warn'); toast('Notfall-Modus: KI rechnet auf diesem Gerät (langsamer)', true); }
      if (!fallback && ki.useFallback) { log('Haupt-KI wieder erreichbar – Notfall-Modus beendet.', 'ok'); toast('Haupt-KI wieder verbunden'); }
      ki.useFallback = fallback;
      retries = 0;
      ki.server = s;
      const dev = s.gpu ? `${s.gpu.name} · ${fmt(s.gpu.vram_gb, 0)} GB` : 'CPU (ohne Grafikkarte – langsamer, CLIPDraw/Bild-KI kaum nutzbar)';
      el.className = 'ki-status ' + (fallback ? 'bad' : 'ok');
      el.innerHTML = fallback
        ? `<b>⚠ Notfall-Modus: KI auf diesem Gerät</b><span>Der Haupt-Server (${app.esc(primary())}) antwortet nicht. Porträts gehen weiter, dauern aber länger · ${app.esc(dev)}</span>`
        : `<b>KI bereit</b><span>${app.esc(dev)}</span>`;
      if (fallback) retryTimer = setTimeout(checkServer, 15000);      // regelmäßig prüfen, ob der Haupt-Server zurück ist
      $('kiDot').className = 'ki-dot on';
      const sel = $('clipModel'), cur = store.get('plotlet.ki.ui', {}).clipModel || sel.value;
      sel.innerHTML = Object.entries(s.clip_models).map(([k, l]) => `<option value="${k}">${app.esc(l)}</option>`).join('');
      if (cur && s.clip_models[cur]) sel.value = cur;
      if (s.task && s.task.status === 'running' && !ki.clip) pollClip(s.task.id);
    } catch (e) {
      ki.server = null;
      ki.useFallback = false;
      retries++;
      const why = e.name === 'AbortError' ? 'Keine Antwort (Zeitüberschreitung)' : /start\.bat|Zugangsschlüssel/.test(e.message) ? e.message : 'Keine Verbindung';
      el.className = 'ki-status bad';
      el.innerHTML = `<b>KI-Server wird gesucht …</b><span>${app.esc(why)} – neuer Versuch alle 3 s${retries > 1 ? ` (${retries}.)` : ''}.
        Läuft das Fenster von <b>start-ki.bat</b>? Beim Start dauert es ein paar Sekunden, bis die KI bereit ist.${base() ? ` Eingestellte Adresse: ${app.esc(base())}` : ''}</span>`;
      $('kiDot').className = 'ki-dot';
      retryTimer = setTimeout(checkServer, 3000);
    }
    try { updateButtons(); } catch (e) { console.error(e); }
  }
  function needServer() {
    if (ki.server) return true;
    toast('KI-Server nicht erreichbar – start-ki.bat starten', true);
    return false;
  }

  function busy(btn, on, text) {
    if (!btn) return;
    if (on) { btn.dataset.label = btn.textContent; btn.textContent = text || 'Rechnet …'; btn.disabled = true; btn.classList.add('busy'); }
    else { btn.textContent = btn.dataset.label || btn.textContent; btn.disabled = false; btn.classList.remove('busy'); }
  }

  /* ================================================================ Einstellungen merken */

  function setupKeep() {
    const saved = store.get('plotlet.ki.ui', {});
    document.querySelectorAll('[data-pane="ki"] [data-keep]').forEach(el => {
      if (el.id in saved) {
        if (el.type === 'checkbox') el.checked = !!saved[el.id];
        else if (el.tagName !== 'SELECT' || [...el.options].some(o => o.value === saved[el.id])) el.value = saved[el.id];
      }
      const out = document.querySelector(`[data-out="${el.id}"]`);
      if (out) out.textContent = el.value;
      el.addEventListener(el.type === 'range' ? 'input' : 'change', () => {
        const all = store.get('plotlet.ki.ui', {});
        all[el.id] = el.type === 'checkbox' ? el.checked : el.value;
        store.set('plotlet.ki.ui', all);
        if (out) out.textContent = el.value;
        updateButtons();
      });
    });
  }

  /* ================================================================ Kamera */

  async function fillDevices(selectId) {
    const sel = $('camDevice');
    const list = await camera.listDevices();
    const want = selectId || store.get('plotlet.ki.cam', '');
    sel.innerHTML = '<option value="">Standard-Kamera</option>' + list.map(d => `<option value="${app.esc(d.id)}">${app.esc(d.label)}</option>`).join('');
    if (want && list.some(d => d.id === want)) sel.value = want;
  }

  async function camToggle() {
    if (camera.running()) { camera.stop(); updateButtons(); return; }
    const b = $('btnCamStart');
    busy(b, true, 'Startet …');
    try {
      const r = await camera.start($('camDevice').value);
      store.set('plotlet.ki.cam', r.id || $('camDevice').value);
      await fillDevices(r.id);     // nach der Freigabe sind die Gerätenamen bekannt
      $('camInfo').textContent = `${r.label || 'Kamera'} · ${r.info}`;
      log(`Kamera an: ${r.label || ''} ${r.info}`, 'ok');
      const [w] = camera.size();
      if (w && w < 1920) log('Hinweis: Die Kamera liefert weniger als Full-HD. Für genaue Prüfungen besser USB 3 und 4K verwenden.', 'warn');
    } catch (e) {
      const msg = e.name === 'NotAllowedError' ? 'Kamera-Zugriff wurde nicht erlaubt' : e.name === 'NotReadableError' ? 'Kamera wird schon von einem anderen Programm benutzt' : e.message;
      toast(msg, true); log('Kamera: ' + msg, 'err');
    } finally { busy(b, false); updateButtons(); }
  }

  function updateButtons() {
    const on = camera.running();
    $('btnCamStart').textContent = on ? 'Ausschalten' : 'Einschalten';
    $('btnCamStart').className = 'btn sm ' + (on ? '' : 'primary');
    $('btnCamWin').disabled = !on;
    $('btnCamWin').textContent = camera.visible() ? 'Fenster ausblenden' : 'Fenster zeigen';
    $('clipRefOpts').hidden = !$('clipRef').checked;
    const sd = $('t2dMethod').value !== 'clip';
    $('sdOpts').hidden = !sd; $('clipOpts').hidden = sd;
    const busyClip = ki.clip && ki.clip.running;
    $('btnClip').disabled = !!busyClip;
    $('btnClipCancel').disabled = !busyClip;
    $('calInfo').textContent = ki.calib ? 'Kalibriert ✓ – Lage im Kamerafenster prüfen (Zeichnung einblenden).' : 'Noch nicht kalibriert.';
    const n = ki.missing.length;
    $('btnFix').disabled = !n || app.jobActive();
    $('btnFix').textContent = n ? `Nachzeichnen (${n})` : 'Nachzeichnen';
    syncQuads();
  }

  // Welche Vierecke im Kamerafenster sichtbar/ziehbar sind, hängt von der geöffneten Karte ab
  // Maßgeblich sind die gerade OFFENEN Karten (nicht die zuletzt angeklickte)
  const cardOpen = k => { const d = document.querySelector(`[data-pane="ki"] details[data-ki="${k}"]`); return !!(d && d.open); };
  function syncQuads() {
    const selMode = cardOpen('scan') || cardOpen('model') || cardOpen('clip');
    camera.setQuad('sel', selMode || ki.sel ? {
      pts: ki.sel, color: '#4d8dff', editable: selMode, visible: selMode, drawable: selMode,
      labels: ['1', '2', '3', '4'], hint: 'Bereich mit der Maus aufziehen'
    } : null);
    const watchOpen = cardOpen('watch');
    camera.setQuad('calib', ki.calib ? {
      pts: ki.calib, color: '#ff9a1f', editable: watchOpen && !app.jobActive(), visible: watchOpen || app.jobActive(),
      labels: ['Start links', 'Start rechts', '', ''], edgeLabel: 'Start (Nullpunkt)'
    } : null);
  }

  camera.onQuadChange = (name, pts) => {
    if (name === 'sel') { ki.sel = pts.map(p => p.slice()); store.set('plotlet.ki.sel', ki.sel); }
    if (name === 'calib') { setCalib(pts.map(p => p.slice()), false); }
  };

  const bbox = q => {
    const xs = q.map(p => p[0]), ys = q.map(p => p[1]);
    return [Math.min(...xs), Math.min(...ys), Math.max(...xs), Math.max(...ys)];
  };

  /* ================================================================ Bildquelle */

  function pickFile() {
    return new Promise((resolve, reject) => {
      const inp = document.createElement('input');
      inp.type = 'file'; inp.accept = 'image/*';
      inp.onchange = () => {
        const f = inp.files[0];
        if (!f) return reject(new Error('Keine Datei gewählt'));
        const r = new FileReader();
        r.onload = () => {
          const img = new Image();
          img.onload = () => {
            // Sehr große Fotos verkleinern (Upload-Größe)
            const s = Math.min(1, 3840 / Math.max(img.width, img.height));
            const c = document.createElement('canvas');
            c.width = Math.round(img.width * s); c.height = Math.round(img.height * s);
            const x = c.getContext('2d'); x.fillStyle = '#fff'; x.fillRect(0, 0, c.width, c.height); x.drawImage(img, 0, 0, c.width, c.height);
            resolve({ dataURL: c.toDataURL('image/jpeg', 0.92), w: c.width, h: c.height, name: f.name.replace(/\.[^.]+$/, '') });
          };
          img.onerror = () => reject(new Error('Bild konnte nicht gelesen werden'));
          img.src = r.result;
        };
        r.readAsDataURL(f);
      };
      inp.click();
    });
  }

  function showResult(r, title) {
    const el = $('kiResult');
    el.hidden = false;
    el.innerHTML = `<div class="ki-result-head"><b>${app.esc(title)}</b><button class="link small" id="kiResultClose">ausblenden</button></div>
      <img src="${r.preview}" alt="Erkannte Linien">
      <div class="hint">${r.polys.length.toLocaleString('de')} Linien · ${r.polys.reduce((s, p) => s + p.length, 0).toLocaleString('de')} Punkte · ${fmt(r.ms / 1000, 1)} s auf dem Server</div>`;
    $('kiResultClose').onclick = () => { el.hidden = true; };
  }

  /* ================================================================ Scannen (2D) */

  async function runScan(fromFile) {
    if (!needServer() || app.jobActive()) return;
    const btn = fromFile ? null : $('btnScan');
    busy(btn, true);
    try {
      const img = fromFile ? await pickFile() : await camera.grabFresh({ delay: 150 });
      let quad = fromFile ? null : ki.sel;
      if (!quad) {
        const d = await api('/api/detect', { image: img.dataURL });
        if (d.quad && d.score > 0.03) {
          quad = d.quad;
          if (!fromFile) { ki.sel = quad; store.set('plotlet.ki.sel', quad); syncQuads(); }
        } else log('Kein Blatt erkannt – das ganze Bild wird verwendet.', 'warn');
      }
      const method = $('scanMethod').value;
      let aspect = parseFloat($('scanAspect').value) || null;
      if (aspect && quad) {
        const P = quad.map(([u, v]) => [u * img.w, v * img.h]);
        const qw = Math.hypot(P[1][0] - P[0][0], P[1][1] - P[0][1]) + Math.hypot(P[2][0] - P[3][0], P[2][1] - P[3][1]);
        const qh = Math.hypot(P[3][0] - P[0][0], P[3][1] - P[0][1]) + Math.hypot(P[2][0] - P[1][0], P[2][1] - P[1][1]);
        if (qw < qh) aspect = 1 / aspect;   // Hochformat
      }
      const r = await api('/api/vectorize', {
        image: img.dataURL, method, quad, aspect, detail: parseFloat($('scanDetail').value), smooth: 1, resolution: 1400
      });
      const names = { centerline: 'Scan', outline: 'Umriss', lineart: 'Scan (KI)', edges: 'Scan (Kanten)' };
      showResult(r, names[method] || 'Scan');
      app.addPolys(r.polys, (img.name ? img.name + ' – ' : '') + (names[method] || 'Scan'), { x: 0, y: 0, w: r.w, h: r.h },
        { info: `Scan, ${$('scanMethod').selectedOptions[0].text}`, dataURL: r.photo, showRef: false });
    } catch (e) { toast('Scan fehlgeschlagen: ' + e.message, true); log('Scan: ' + e.message, 'err'); }
    finally { busy(btn, false); }
  }

  async function detectSel() {
    if (!needServer()) return;
    const b = $('btnScanDetect');
    busy(b, true, 'Sucht …');
    try {
      const img = await camera.grabFresh();
      const d = await api('/api/detect', { image: img.dataURL });
      if (!d.quad || d.score < 0.03) { toast('Kein Blatt gefunden – Ecken im Kamerafenster von Hand ziehen', true); newSel(); return; }
      ki.sel = d.quad; store.set('plotlet.ki.sel', ki.sel);
      camera.show(true); syncQuads();
      toast('Blatt erkannt – Ecken lassen sich im Kamerafenster noch verschieben');
    } catch (e) { toast(e.message, true); }
    finally { busy(b, false); }
  }
  function newSel() {
    ki.sel = [[0.15, 0.15], [0.85, 0.15], [0.85, 0.85], [0.15, 0.85]];
    store.set('plotlet.ki.sel', ki.sel);
    if (camera.running()) camera.show(true);
    syncQuads(); updateButtons();
  }

  /* ================================================================ Modell zeichnen */

  async function runModel(fromFile) {
    if (!needServer() || app.jobActive()) return;
    const btn = fromFile ? null : $('btnModel');
    busy(btn, true, 'KI zeichnet …');
    try {
      const img = fromFile ? await pickFile() : await camera.grabFresh({ delay: 100, crop: ki.sel ? bbox(ki.sel) : null });
      const style = $('modelStyle').value;
      const r = await api('/api/vectorize', {
        image: img.dataURL, method: style, detail: parseFloat($('modelDetail').value), smooth: parseFloat($('modelSmooth').value),
        // „Nur Umriss“ braucht immer das Freistellen, sonst wird bei unruhigem Hintergrund der Raum umrandet
        isolate: $('modelIsolate').checked || style === 'outline', outline: $('modelOutline').checked, resolution: 1200
      });
      const label = $('modelStyle').selectedOptions[0].text;
      showResult(r, 'Modell: ' + label);
      app.addPolys(r.polys, (img.name || 'Modell') + ' – ' + label.replace(/ \(.*\)/, ''), { x: 0, y: 0, w: r.w, h: r.h },
        { info: `Modell, ${label}`, dataURL: r.photo, showRef: false });
    } catch (e) { toast('Zeichnen fehlgeschlagen: ' + e.message, true); log('Modell: ' + e.message, 'err'); }
    finally { busy(btn, false); }
  }

  /* ================================================================ Text -> Bild-KI -> Linien */

  let sdSeed = Math.floor(Math.random() * 1e6);
  async function runSd(newSeed) {
    if (!needServer()) return;
    const prompt = $('clipPrompt').value.trim();
    if (!prompt) { toast('Bitte beschreiben, was gezeichnet werden soll', true); $('clipPrompt').focus(); return; }
    if (newSeed) sdSeed = Math.floor(Math.random() * 1e6);
    const b = newSeed ? $('btnSdMore') : $('btnSd');
    const first = ki.server && !ki.server.txt2img_cached;
    busy(b, true, first ? 'Lädt Modell (einmalig) …' : 'Malt …');
    $('sdInfo').textContent = first ? 'Beim ersten Mal wird die Bild-KI geladen (ca. 2,5 GB) – das dauert einige Minuten.' : '';
    try {
      const r = await api('/api/txt2img', { prompt, style: $('sdStyle').value, n: 4, seed: sdSeed });
      if (ki.server) ki.server.txt2img_cached = true;
      const grid = $('sdGrid');
      grid.innerHTML = r.images.map((u, i) => `<button data-i="${i}" title="Diesen Entwurf auf die Karte"><img src="${u}" alt="Entwurf ${i + 1}"><span>${i + 1}</span></button>`).join('');
      grid.querySelectorAll('button').forEach(btn => btn.addEventListener('click', () => pickSd(btn, r.images[+btn.dataset.i], prompt)));
      $('sdInfo').textContent = `4 Entwürfe in ${fmt(r.ms / 1000, 1)} s – einen anklicken, um ihn in Plotter-Linien umzuwandeln.`;
    } catch (e) { toast('Bild-KI: ' + e.message, true); log('Bild-KI: ' + e.message, 'err'); $('sdInfo').textContent = ''; }
    finally { busy(b, false); }
  }

  async function pickSd(btn, dataURL, prompt) {
    if (app.jobActive() || btn.classList.contains('busy')) return;
    btn.classList.add('busy');
    $('sdInfo').textContent = 'Wandle in Linien um …';
    try {
      // Die Bilder sind bereits Linienzeichnungen -> Mittellinien: jede Linie wird genau einmal gezogen
      const r = await api('/api/vectorize', { image: dataURL, method: 'centerline', detail: parseFloat($('sdDetail').value), smooth: 1, resolution: 1100 });
      showResult(r, `Bild-KI: ${prompt}`);
      app.addPolys(r.polys, prompt.slice(0, 32), { x: 0, y: 0, w: r.w, h: r.h },
        { info: `Bild-KI (${$('sdStyle').selectedOptions[0].text}): „${prompt}“`, dataURL, showRef: false });
      btn.classList.add('picked');
      $('sdInfo').textContent = `${r.polys.length} Linien liegen jetzt auf der Karte.`;
    } catch (e) { toast('Umwandeln fehlgeschlagen: ' + e.message, true); $('sdInfo').textContent = ''; }
    finally { btn.classList.remove('busy'); }
  }

  /* ================================================================ CLIPDraw */

  function drawClip(polys, size) {
    const c = $('clipCanvas'), x = c.getContext('2d'), k = c.width / size;
    x.fillStyle = '#fff'; x.fillRect(0, 0, c.width, c.height);
    x.strokeStyle = '#1d2433'; x.lineWidth = Math.max(1, parseFloat($('clipWidth').value) * k * 0.8);
    x.lineCap = 'round'; x.lineJoin = 'round';
    x.beginPath();
    for (const p of polys || []) {
      if (p.length < 2) continue;
      x.moveTo(p[0][0] * k, p[0][1] * k);
      for (let i = 1; i < p.length; i++) x.lineTo(p[i][0] * k, p[i][1] * k);
    }
    x.stroke();
  }

  async function runClip() {
    if (!needServer()) return;
    const prompt = $('clipPrompt').value.trim();
    const useRef = $('clipRef').checked;
    if (!prompt && !useRef) { toast('Bitte beschreiben, was gezeichnet werden soll', true); $('clipPrompt').focus(); return; }
    const body = {
      prompt, negative: $('clipNeg').value, model: $('clipModel').value,
      strokes: +$('clipStrokes').value, iterations: +$('clipIters').value, segments: +$('clipSegs').value,
      width: parseFloat($('clipWidth').value), seed: parseInt($('clipSeed').value) || 0, augs: 6
    };
    try {
      if (useRef) {
        const img = await camera.grabFresh({ crop: ki.sel ? bbox(ki.sel) : null, maxDim: 1024 });
        body.image = img.dataURL;
        body.ref_weight = parseFloat($('clipRefW').value);
        body.shape_weight = parseFloat($('clipShapeW').value);
      }
      const { id } = await api('/api/clipdraw', body);
      log(`CLIPDraw gestartet: „${prompt || 'Vorlagenbild'}“ · ${body.strokes} Striche · ${body.iterations} Iterationen`, 'info');
      pollClip(id, body);
    } catch (e) { toast('CLIPDraw: ' + e.message, true); }
  }

  async function pollClip(id, body) {
    const c = ki.clip = { id, running: true, polys: null, size: 224, body: body || {}, iter: -1 };
    $('btnClipAdd').hidden = true;
    updateButtons();
    while (ki.clip === c) {
      let s;
      try { s = await api(`/api/task/${id}?since=${c.iter}`); }
      catch (e) { $('clipInfo').textContent = 'Verbindung zum KI-Server verloren …'; await sleep(2000); continue; }
      if (s.polys) { c.polys = s.polys; c.size = s.size || c.size; drawClip(c.polys, c.size); }
      c.iter = s.iter;
      const pct = s.total ? Math.round(100 * s.iter / s.total) : 0;
      const sc = s.score != null ? ` · Übereinstimmung ${fmt(s.score * 100, 1)} %` : '';
      $('clipInfo').textContent = s.status === 'running'
        ? `${s.stage || ''} ${s.iter ? `${s.iter}/${s.total} (${pct} %)` : ''}${sc} · ${Math.round(s.elapsed)} s`
        : s.status === 'done' ? `Fertig in ${Math.round(s.seconds)} s${sc}` : s.status === 'cancelled' ? 'Abgebrochen.' : 'Fehler: ' + (s.error || '?');
      if (s.status !== 'running') {
        c.running = false;
        if (s.status === 'done' && c.polys) {
          addClip(c);
          toast('CLIPDraw fertig – liegt jetzt auf der Karte');
        } else if (s.status === 'error') { toast('CLIPDraw: ' + s.error, true); log('CLIPDraw: ' + s.error, 'err'); }
        else if (c.polys) $('btnClipAdd').hidden = false;
        updateButtons();
        return;
      }
      await sleep(700);
    }
  }
  function addClip(c) {
    const name = 'CLIPDraw: ' + ((c.body.prompt || 'Vorlage').slice(0, 32));
    app.addPolys(c.polys, name, { x: 0, y: 0, w: c.size, h: c.size },
      { info: `CLIPDraw „${c.body.prompt || ''}“ · ${c.body.strokes || '?'} Striche · Seed ${c.body.seed || 0}` });
  }

  /* ================================================================ Kalibrierung */

  const worldCorners = () => [[-S.workW / 2, 0], [S.workW / 2, 0], [S.workW / 2, S.workH], [-S.workW / 2, S.workH]];
  let projCache = { key: null, polys: null };

  function setCalib(pts, announce) {
    ki.calib = pts;
    store.set('plotlet.ki.calib', pts);
    projCache.key = null;
    syncQuads(); updateButtons();
    if (announce) log('Kamera kalibriert.', 'ok');
  }
  const worldToCam = () => ki.calib ? camera.solveH(worldCorners(), ki.calib) : null;

  async function calibDetect() {
    if (!needServer()) return;
    const b = $('btnCalDetect');
    busy(b, true, 'Sucht …');
    try {
      const img = await camera.grabFresh();
      const d = await api('/api/detect', { image: img.dataURL });
      if (!d.quad || d.score < 0.03) { toast('Keine Karte gefunden – „Ecken setzen“ und von Hand ziehen', true); return; }
      // Lange Kartenseite = Arbeitsbereich-Breite: passende Drehung der Eckenzuordnung wählen
      const P = d.quad.map(([u, v]) => [u * img.w, v * img.h]);
      const top = Math.hypot(P[1][0] - P[0][0], P[1][1] - P[0][1]), left = Math.hypot(P[3][0] - P[0][0], P[3][1] - P[0][1]);
      const wantWide = S.workW >= S.workH;
      const k = (top >= left) === wantWide ? 0 : 1;
      setCalib([0, 1, 2, 3].map(i => d.quad[(i + k) % 4]), true);
      camera.show(true);
      toast('Karte erkannt. Liegt die dicke orange Kante nicht an der Start-Seite: „180° drehen“.');
    } catch (e) { toast(e.message, true); }
    finally { busy(b, false); }
  }
  function calibRotate() {
    if (!ki.calib) { toast('Erst kalibrieren', true); return; }
    setCalib([2, 3, 0, 1].map(i => ki.calib[i]), false);
  }
  function calibManual() {
    if (!ki.calib) {
      const ar = S.workW / S.workH, [vw, vh] = camera.size();
      const h = 0.6, w = Math.min(0.8, h * ar * (vh || 9) / (vw || 16));
      setCalib([[0.5 - w / 2, 0.2], [0.5 + w / 2, 0.2], [0.5 + w / 2, 0.2 + h], [0.5 - w / 2, 0.2 + h]], false);
    }
    document.querySelector('[data-pane="ki"] details[data-ki="watch"]').open = true;
    camera.show(true); syncQuads();
    toast('Die vier orangen Punkte im Kamerafenster auf die Ecken des Arbeitsbereichs ziehen');
  }

  // Erwartete Linien ins Kamerabild projizieren (für die Einblendung)
  function projected(polys, maxPts) {
    const H = worldToCam();
    if (!H) return [];
    const total = polys.reduce((s, p) => s + p.length, 0);
    const step = Math.max(1, Math.ceil(total / (maxPts || 40000)));
    return polys.map(p => {
      const out = [];
      for (let i = 0; i < p.length; i += step) out.push(camera.applyH(H, p[i][0], p[i][1]));
      if ((p.length - 1) % step) out.push(camera.applyH(H, p[p.length - 1][0], p[p.length - 1][1]));
      return out;
    });
  }
  camera.lines = () => {
    if (!ki.calib) return [];
    if (!cardOpen('watch') && !app.jobActive()) return [];
    const sets = [];
    if ($('watchProject').checked) {
      const res = app.state.result;
      if (res && res.polys.length) {
        if (projCache.key !== res || projCache.calib !== ki.calib) projCache = { key: res, calib: ki.calib, polys: projected(res.polys) };
        sets.push({ polys: projCache.polys, color: '#2fd3ff', width: 1, alpha: 0.55 });
      }
      // Rahmen des sicheren Bereichs
      const r = app.safeRect();
      sets.push({ polys: projected([[[r.x0, r.y0], [r.x1, r.y0], [r.x1, r.y1], [r.x0, r.y1], [r.x0, r.y0]]]), color: '#ff9a1f', width: 1, alpha: 0.5 });
    }
    if (ki.missing.length) sets.push({ polys: projected(ki.missing), color: '#ff3b30', width: 3, alpha: 0.95 });
    // Aktuelle Stiftposition
    const p = app.state.pos;
    sets.push({ polys: projected([[[p.x - 25, p.y], [p.x + 25, p.y]], [[p.x, p.y - 25], [p.x, p.y + 25]]]), color: '#ff3bd4', width: 2, alpha: 1 });
    return sets;
  };

  /* ================================================================ Prüfen */

  async function doCheck(polys, opts) {
    opts = opts || {};
    if (!ki.calib) throw new Error('Kamera ist nicht kalibriert (Zuschauen & korrigieren → Karte erkennen)');
    if (!ki.server) throw new Error('KI-Server nicht erreichbar');
    const img = await camera.grabFresh({ delay: opts.delay == null ? 400 : opts.delay });
    const round = v => Math.round(v * 10) / 10;
    const res = await api('/api/check', {
      image: img.dataURL, corners: ki.calib, work_w: S.workW, work_h: S.workH, steps_per_mm: S.stepsPerMm,
      polys: polys.map(p => p.map(([x, y]) => [round(x), round(y)])),
      recent_from: opts.recentFrom == null ? null : opts.recentFrom, report_from: opts.reportFrom || 0,
      tol_mm: parseFloat($('watchTol').value) || 0.8, min_gap_mm: parseFloat($('watchGap').value) || 1.5,
      pen_mm: S.penWidth, sensitivity: parseFloat($('watchSens').value),
      alt_offsets_mm: ki.drifts
    });
    ki.missing = res.missing || [];
    showCheck(res);
    refineCalib(res);
    app.requestDraw(); camera.redraw(); updateButtons();
    return res;
  }

  // Liegt die ganze Zeichnung gleichmäßig neben der Einblendung, war die Kalibrierung ungenau -> nachführen
  function refineCalib(res) {
    const [ox, oy] = res.offset_mm || [0, 0];
    if (Math.hypot(ox, oy) < 0.25 || res.coverage < 0.6 || res.known_frac < 0.3) return;
    const H = worldToCam();
    if (!H) return;
    const dx = ox * S.stepsPerMm, dy = oy * S.stepsPerMm;
    setCalib(worldCorners().map(([x, y]) => camera.applyH(H, x + dx, y + dy)), false);
    log(`Kalibrierung um ${fmt(ox, 1)} / ${fmt(oy, 1)} mm nachgeführt.`, 'dim');
  }

  function showCheck(res) {
    const pct = Math.round(res.coverage * 100);
    const cls = pct >= 97 ? 'ok' : pct >= 85 ? 'warn' : 'bad';
    const drift = Math.hypot(...res.drift_mm);
    $('checkResult').innerHTML = `
      <div class="check-stats">
        <div><span>Gezeichnet</span><b class="${cls}">${pct} %</b></div>
        <div><span>Fehlt</span><b>${fmt(res.missing_mm, 0)} mm</b></div>
        <div><span>Sichtbar</span><b>${Math.round(res.known_frac * 100)} %</b></div>
      </div>
      <div class="hint">${res.missing.length} fehlende Stück(e) · Lagefehler Kamera ${fmt(Math.hypot(...res.offset_mm), 1)} mm${drift >= 0.3 ? ` · <b>Versatz zuletzt ${fmt(res.drift_mm[0], 1)} / ${fmt(res.drift_mm[1], 1)} mm</b>` : ''} · ${fmt(res.ms / 1000, 1)} s</div>
      <img class="check-img" src="${res.preview}" alt="Prüfbild" title="grün = gezeichnet, rot = fehlt, grau = verdeckt oder nicht im Bild">`;
  }

  // Linien, die geprüft werden sollen, wenn gerade kein Auftrag läuft
  function polysToCheck() {
    if (ki.mainPolys && ki.mainPolys.length) return ki.mainPolys;
    const r = app.ensureResult();
    return r ? r.polys : [];
  }

  async function manualCheck() {
    if (app.jobActive()) {
      app.state.job.checkNow = true;
      toast('Wird geprüft, sobald der Stift das nächste Mal oben ist');
      return;
    }
    const b = $('btnCheck');
    busy(b, true, 'Prüft …');
    try {
      const polys = polysToCheck();
      if (!polys.length) throw new Error('Noch nichts gezeichnet');
      const res = await doCheck(polys, { delay: 0 });
      log(`Prüfung: ${Math.round(res.coverage * 100)} % gezeichnet, ${res.missing.length} fehlende Stück(e).`, res.missing.length ? 'warn' : 'ok');
    } catch (e) { toast(e.message, true); }
    finally { busy(b, false); updateButtons(); }
  }

  function fixNow() {
    if (!ki.missing.length) return;
    if (!app.isConnected()) { toast('Bitte zuerst den Plotter verbinden', true); return; }
    const m = ki.missing; ki.missing = [];
    ki.extra.push(...m);
    ki.passes++;
    app.plotPolys(m, `Korrektur (${m.length} Stück)`);
    updateButtons();
  }

  /* ================================================================ Prüfpunkte im laufenden Plot */

  const watchReady = () => ki.calib && ki.server && camera.running();
  // Weniger als die Hälfte der sichtbaren Linien gefunden -> eher Kamera/Kalibrierung/Licht falsch als echte Lücken
  const plausible = res => !(res.known_frac > 0.2 && res.coverage < 0.5);
  const stepCmds = job => Math.max(20, Math.round(job.total * Math.min(100, Math.max(5, parseFloat($('watchEvery').value) || 20)) / 100));

  PL.hooks.wantCheck = (job, i) => {
    if (!job._kiInit) { job._kiInit = true; if (!job.custom && job.from === 0) { ki.extra = []; ki.drifts = []; } }
    if (job.checkNow) return watchReady();
    if (job.custom || !$('watchAuto').checked || !watchReady()) return false;
    if (job._nextCheck == null) job._nextCheck = job.from + stepCmds(job);
    return i >= job._nextCheck;
  };

  PL.hooks.checkpoint = async ({ job, index, cmds, inline }) => {
    job.checkNow = false;
    job._nextCheck = index + stepCmds(job);
    const polys = app.drawnPolys(cmds, index);
    if (!polys.length) return;
    // Stift aus dem Bild fahren
    const park = $('watchPark').value;
    if (park !== 'none') {
      await inline.pen('up');
      if (park === 'home') await inline.moveAbs(0, 0);
      else await inline.moveAbs(0, S.workH - S.margin);
    }
    const recentFrom = job._lastCheckPolys || 0;
    const reportFrom = job._prevCheckPolys || 0;     // überlappendes Fenster: was letztes Mal verdeckt war, wird nachgeholt
    log(`Kamera-Prüfung bei ${Math.round(100 * index / job.total)} % …`, 'dim');
    const res = await doCheck(polys, { recentFrom, reportFrom });
    job._prevCheckPolys = recentFrom;
    job._lastCheckPolys = polys.length;
    log(`  ${Math.round(res.coverage * 100)} % gezeichnet, ${res.missing.length} Lücke(n), Versatz ${fmt(res.drift_mm[0], 1)} / ${fmt(res.drift_mm[1], 1)} mm`, 'dim');

    // Plausibilität: sieht die Kamera kaum etwas von der Zeichnung, nichts blind korrigieren
    if (!plausible(res)) {
      job.paused = true; job.pauseStart = performance.now();
      log(`Die Kamera findet nur ${Math.round(res.coverage * 100)} % der Linien – Auftrag pausiert, nichts korrigiert. Kalibrierung, Licht und Stift prüfen, dann „Weiter“.`, 'err');
      toast('Kamera-Prüfung unplausibel – Auftrag pausiert', true);
      return;
    }
    const dr = handleDrift(res, inline.shift);
    if (dr === 'big') {
      job.paused = true; job.pauseStart = performance.now();
      toast('Großer Versatz erkannt – Auftrag pausiert', true);
      return;
    }
    if (res.missing.length && $('watchFix').checked) {
      log(`Zeichne ${res.missing.length} fehlende(s) Stück(e) nach (${fmt(res.missing_mm, 0)} mm) …`, 'warn');
      await inline.plotPolys(res.missing);
      ki.extra.push(...res.missing);
      ki.missing = [];
      updateButtons();
    }
  };

  // Schrittverlust: die neuesten Linien liegen gegenüber den älteren verschoben.
  // Rückgabe: 'none' | 'unsure' | 'fixed' | 'big'
  function handleDrift(res, shift) {
    const [dx, dy] = res.drift_mm || [0, 0], d = Math.hypot(dx, dy);
    const tol = parseFloat($('watchTol').value) || 0.8;
    if (!$('watchDrift').checked || d < Math.max(0.6, tol * 0.75)) return 'none';
    // sicher, wenn ein nennenswerter Teil der neuesten Linien eindeutig mit diesem Versatz zusammenpasst
    const sure = (res.drift_support || 0) >= 0.15;
    if (!sure) { log(`Möglicher Versatz von ${fmt(d, 1)} mm, aber zu unsicher erkannt – nicht ausgeglichen.`, 'dim'); return 'unsure'; }
    if (d > 6) { log(`Großer Versatz von ${fmt(d, 1)} mm – bitte Plotter und Karte prüfen.`, 'err'); return 'big'; }
    shift(dx * S.stepsPerMm, dy * S.stepsPerMm);
    ki.drifts.push([dx, dy]);
    log(`Versatz von ${fmt(dx, 1)} / ${fmt(dy, 1)} mm erkannt (Schrittverlust?) – wird ab jetzt ausgeglichen.`, 'warn');
    return 'fixed';
  }

  PL.hooks.jobEnd = async job => {
    syncQuads();
    const isCorr = job.custom && job.custom.kind === 'correction';
    if (!job.custom) { ki.mainPolys = app.drawnPolys(job.cmds, job.index); ki.passes = 0; }
    updateButtons();
    if (!job.finished || !$('watchFinal').checked || !watchReady() || !ki.mainPolys) return;
    if (isCorr && ki.passes >= 2) { log('Zwei Korrekturdurchgänge erledigt – weitere bitte von Hand starten.', 'dim'); return; }
    log('Abschlussprüfung mit der Kamera …', 'info');
    // Auch bereits nachgezeichnete Stücke prüfen: liegen sie verschoben, hat der Plotter Schritte verloren
    const extra = ki.extra.slice();
    const res = await doCheck(ki.mainPolys.concat(extra), { delay: 600, recentFrom: extra.length ? ki.mainPolys.length : null });
    log(`Ergebnis: ${Math.round(res.coverage * 100)} % gezeichnet, ${res.missing.length} fehlende Stück(e).`, res.missing.length ? 'warn' : 'ok');
    if (!plausible(res)) {
      log('Die Kamera findet kaum Linien – es wird nichts automatisch nachgezeichnet. Kalibrierung und Licht prüfen.', 'err');
      return;
    }
    if (handleDrift(res, (dx, dy) => app.shiftPos(dx, dy)) === 'big') return;
    if (res.missing.length && $('watchFix').checked && app.isConnected()) {
      ki.passes++;
      const m = res.missing; ki.missing = [];
      ki.extra.push(...m);
      app.plotPolys(m, `Korrektur ${ki.passes} (${m.length} Stück)`);
    } else if (!res.missing.length) toast('Kamera-Prüfung: alles gezeichnet ✓');
  };

  // Fehlende Linien rot auf der Karte zeigen
  PL.hooks.drawOverlay = (ctx, px) => {
    if (!ki.missing.length) return;
    ctx.strokeStyle = '#ff3b30'; ctx.lineWidth = px(3.5); ctx.lineCap = 'round'; ctx.lineJoin = 'round'; ctx.globalAlpha = 0.85;
    ctx.beginPath();
    for (const p of ki.missing) {
      ctx.moveTo(p[0][0], p[0][1]);
      for (let k = 1; k < p.length; k++) ctx.lineTo(p[k][0], p[k][1]);
    }
    ctx.stroke();
  };

  /* ================================================================ Start */

  function init() {
    try { setupKeep(); } catch (e) { console.error(e); }
    checkServer();
    $('btnCamStart').addEventListener('click', camToggle);
    $('btnCamWin').addEventListener('click', () => { camera.show(!camera.visible()); updateButtons(); });
    $('camWinClose').addEventListener('click', () => setTimeout(updateButtons));
    $('camDevice').addEventListener('change', () => { store.set('plotlet.ki.cam', $('camDevice').value); if (camera.running()) { camera.stop(); camToggle(); } });

    $('btnScan').addEventListener('click', () => runScan(false));
    $('btnScanFile').addEventListener('click', () => runScan(true));
    $('btnScanDetect').addEventListener('click', detectSel);
    $('btnSelNew').addEventListener('click', newSel);
    $('btnSelClear').addEventListener('click', () => { ki.sel = null; store.set('plotlet.ki.sel', null); syncQuads(); });
    $('btnModel').addEventListener('click', () => runModel(false));
    $('btnModelFile').addEventListener('click', () => runModel(true));

    $('btnClip').addEventListener('click', runClip);
    $('btnSd').addEventListener('click', () => runSd(false));
    $('btnSdMore').addEventListener('click', () => runSd(true));
    $('btnClipCancel').addEventListener('click', async () => {
      if (ki.clip) { try { await api(`/api/task/${ki.clip.id}/cancel`, {}); } catch (e) {} }
    });
    $('btnClipAdd').addEventListener('click', () => { if (ki.clip && ki.clip.polys) { addClip(ki.clip); $('btnClipAdd').hidden = true; } });
    $('btnClipSeed').addEventListener('click', () => { $('clipSeed').value = Math.floor(Math.random() * 100000); $('clipSeed').dispatchEvent(new Event('change')); });
    $('clipPrompt').addEventListener('keydown', e => {
      if (e.key === 'Enter' && (e.ctrlKey || e.metaKey)) { e.preventDefault(); $('t2dMethod').value === 'clip' ? runClip() : runSd(false); }
    });

    $('btnCalDetect').addEventListener('click', calibDetect);
    $('btnCalRotate').addEventListener('click', calibRotate);
    $('btnCalManual').addEventListener('click', calibManual);
    $('watchProject').addEventListener('change', () => camera.redraw());
    $('btnCheck').addEventListener('click', manualCheck);
    $('btnFix').addEventListener('click', fixNow);
    $('btnKiRetry').addEventListener('click', checkServer);
    $('kiUrl').addEventListener('change', checkServer);
    $('kiToken').addEventListener('change', checkServer);
    $('kiFallback').addEventListener('change', checkServer);

    // Welche Karte ist aktiv? Bestimmt, was im Kamerafenster bearbeitet werden kann
    document.querySelectorAll('[data-pane="ki"] details[data-ki]').forEach(d => d.addEventListener('toggle', () => {
      if (d.open) ki.active = d.dataset.ki;
      else if (ki.active === d.dataset.ki) ki.active = null;
      if (d.open && camera.running() && d.dataset.ki !== 'clip') camera.show(true);
      updateButtons();
    }));
    // Fortschritt/Ende eines Auftrags ändern, was im Kamerafenster sichtbar ist
    setInterval(() => { if (camera.visible()) syncQuads(); }, 1000);

    if (camera.supported()) fillDevices().catch(() => {});
    else $('camInfo').textContent = 'Dieser Browser unterstützt keine Kameras.';
    updateButtons();
  }

  // Für js/kiosk.js (Selfie-Modus, Eine-Linie-Porträt)
  PL.ki = {
    api, needServer, busy, pickFile,
    get ready() { return !!ki.server; },
    get fallback() { return !!ki.useFallback; },
    get calib() { return ki.calib; },
    get server() { return ki.server; },
    checkServer, probe, primary,
    get sel() { return ki.sel; },
    startCamera: async () => { if (!camera.running()) { await camera.start($('camDevice').value); updateButtons(); } }
  };

  init();
})();
