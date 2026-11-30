// Systemcheck für die Generalprobe: prüft alles, was am Messetag funktionieren muss, und sagt, was zu tun ist.
(function () {
  const app = PL.app, camera = PL.camera, ki = PL.ki, kiosk = PL.kiosk, S = app.S;
  const $ = id => document.getElementById(id);
  const esc = app.esc;

  function row(state, title, detail) {
    const icon = { ok: '✅', warn: '⚠️', bad: '❌', info: 'ℹ️', run: '⏳' }[state];
    return `<div class="sc-row ${state}"><span class="sc-i">${icon}</span><div><b>${esc(title)}</b><small>${detail}</small></div></div>`;
  }

  function brightness() {
    const [vw, vh] = camera.size();
    if (!vw) return null;
    const g = camera.grab({ maxDim: 160, quality: 0.6 });
    return new Promise(res => {
      const img = new Image();
      img.onload = () => {
        const c = document.createElement('canvas'); c.width = img.width; c.height = img.height;
        const x = c.getContext('2d'); x.drawImage(img, 0, 0);
        const d = x.getImageData(0, 0, c.width, c.height).data;
        let s = 0; for (let i = 0; i < d.length; i += 4) s += (d[i] + d[i + 1] + d[i + 2]) / 3;
        res(s / (d.length / 4));
      };
      img.onerror = () => res(null);
      img.src = g.dataURL;
    });
  }

  async function run() {
    const el = $('sysCheck');
    el.hidden = false;
    const rows = [];
    const render = () => { el.innerHTML = `<div class="sc-head"><b>Systemcheck</b><button class="link small" id="scClose">schließen</button></div>` + rows.join(''); $('scClose').onclick = () => { el.hidden = true; }; };
    const add = (...a) => { rows.push(row(...a)); render(); };
    render();

    // 1) Browser
    if (!window.isSecureContext) add('bad', 'Seite unsicher geöffnet', 'Kamera und USB funktionieren nur über <b>http://localhost:8000</b>. Seite über start.bat / start-ki.bat öffnen, nicht über eine IP-Adresse.');
    else add('ok', 'Browser', `${'serial' in navigator ? 'USB (Web Serial) verfügbar' : '<b>Kein Web Serial</b> – Chrome oder Edge verwenden'}`);

    // 2) KI-Server
    const primary = ki.primary();
    const tok = ($('kiToken').value || '').trim();
    try {
      const s = await ki.probe(primary, tok ? { 'X-Plotlet-Token': tok } : {});
      add('ok', primary ? `KI-Server ${primary}` : 'KI-Server (dieses Gerät)', s.gpu ? `${esc(s.gpu.name)}, ${s.gpu.free_gb} GB frei` : 'läuft auf dem Prozessor (langsamer)');
    } catch (e) { add('bad', primary ? `KI-Server ${primary}` : 'KI-Server', `${esc(e.message)}. ${primary ? 'Läuft start-ki-fern.bat zu Hause? Ist Tailscale auf beiden Geräten an?' : 'start-ki.bat starten.'}`); }

    // 3) Reserve
    if (primary) {
      try { const s = await ki.probe('', {}); add('ok', 'Reserve-KI auf diesem Gerät', `bereit${s.gpu ? '' : ' (Prozessor, ca. 10–15 s pro Porträt)'}${$('kiFallback').checked ? '' : ' – aber im KI-Server-Bereich ausgeschaltet'}`); }
      catch (e) { add('warn', 'Reserve-KI auf diesem Gerät', 'nicht verfügbar. Für den Notfall dieses Gerät mit <b>start-ki.bat</b> statt start.bat starten (installiert beim ersten Mal alles).'); }
    }

    // 4) Kamera
    if (!camera.running()) add('warn', 'Kamera', 'aus. Im Reiter KI → Kamera einschalten (nötig für den Selfie-Modus).');
    else {
      const [w, h] = camera.size();
      const b = await brightness();
      if (b != null && b < 8) add('bad', 'Kamera liefert nur Schwarz', `${w}×${h}. Falsche Kamera gewählt (z. B. virtuelle Handy-Kamera ohne Verbindung)? Oder Objektiv abgedeckt.`);
      else add(w >= 1920 ? 'ok' : 'warn', 'Kamera', `${w}×${h}${w < 1920 ? ' – unter Full-HD, Porträts werden ungenauer' : ''}`);
    }

    // 5) Plotter
    const link = app.state.link;
    if (!link) add('warn', 'Plotter', 'nicht verbunden. Oben „Verbinden“ (USB) – erst nach dem Einstecken.');
    else if (link.kind === 'sim') add('warn', 'Plotter', 'nur der <b>Simulator</b> ist verbunden – für echte Karten auf USB umstellen.');
    else add('ok', 'Plotter', link.kind === 'ble' ? 'Bluetooth verbunden' : 'USB verbunden');

    // 6) Stift & Karte
    add('info', 'Stift & Karte', `Stiftbreite ${String(S.penWidth).replace('.', ',')} mm (bestimmt Schraffur-Abstände – unter Maschine anpassen) · Arbeitsbereich ${app.fmtMm(S.workW, 0)} × ${app.fmtMm(S.workH, 0)} mm. Stift am Startpunkt, Karte eingelegt?`);

    // 7) Website
    if (!kiosk.cloudOn()) add('info', 'Handy-Uploads (Website)', 'nicht eingerichtet – optional. Adresse und Betreiber-Schlüssel unter „Handy-Uploads“.');
    else {
      try { const r = await kiosk.cloudApi('/api/inbox'); add('ok', 'Handy-Uploads (Website)', `erreichbar · ${r.items.filter(i => i.status !== 'fertig').length} offene Fotos`); }
      catch (e) { add('bad', 'Handy-Uploads (Website)', esc(e.message)); }
    }

    // 8) Kalibrierung (für Zuschauen & korrigieren und Beamer-AR)
    add(ki.calib ? 'ok' : 'info', 'Kamera-Kalibrierung', ki.calib ? 'vorhanden (Zuschauen & korrigieren, Beamer-AR)' : 'keine – nur nötig für „Zuschauen & korrigieren“ und die AR-Einblendung im Beamer.');

    // 9) Probe-Porträt
    if (ki.ready && camera.running()) {
      rows.push(row('run', 'Probe-Porträt', 'rechnet …')); render();
      const idx = rows.length - 1;
      const t0 = performance.now();
      try {
        const img = camera.grab({ maxDim: 1600 });
        const p = Object.assign(kiosk.params(), { counts: [1200] });
        const r = await ki.api('/api/oneline', Object.assign({ image: img.dataURL }, p));
        const sec = (performance.now() - t0) / 1000;
        rows[idx] = row(r.face ? 'ok' : 'warn', 'Probe-Porträt', `${sec.toFixed(1).replace('.', ',')} s${ki.fallback ? ' (Notfall-Modus)' : ''} · ${r.face ? 'Gesicht erkannt' : '<b>kein Gesicht im Kamerabild</b> – zum Testen vor die Kamera setzen'}`);
      } catch (e) { rows[idx] = row('bad', 'Probe-Porträt', esc(e.message)); }
      render();
    }
    const bad = rows.filter(r => r.includes('sc-row bad')).length, warn = rows.filter(r => r.includes('sc-row warn')).length;
    rows.unshift(row(bad ? 'bad' : warn ? 'warn' : 'ok', bad ? `${bad} Problem(e) beheben` : warn ? 'Bereit – mit Hinweisen' : 'Alles bereit für den Stand 🎉', ''));
    render();
  }

  $('btnSysCheck').addEventListener('click', run);
  PL.syscheck = { run };
})();
