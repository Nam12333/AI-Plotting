// Verbindung zur Beamer-Ansicht (beamer.html): Zeichnung, Fortschritt, Stiftposition, Kalibrierung, QR-Code.
(function () {
  const app = PL.app, ki = PL.ki, kiosk = PL.kiosk, S = app.S;
  const $ = id => document.getElementById(id);
  if (!('BroadcastChannel' in window)) { $('btnBeamer').hidden = true; return; }
  const ch = new BroadcastChannel('plotlet-beamer');
  let sent = { cmds: null, title: null, calib: null, qr: null }, lidx = null, lastProg = '';

  function current() {
    const j = app.state.job;
    if (j && (j.running || j.finished || j.index > 0)) return { cmds: j.cmds, job: j };
    const r = app.state.result;
    return r ? { cmds: r.cmds, job: null } : null;
  }
  function title() {
    const k = kiosk.job;
    if (k.upload) return `Nr. ${k.upload.code}${k.upload.name ? ' · ' + k.upload.name : ''}`;
    const j = app.state.job;
    return j && j.custom ? (j.custom.label || '') : '';
  }

  function sendScene(force) {
    const c = current();
    const qr = kiosk.cloudOn() ? kiosk.cloudBase() + '/qr.svg' : null;
    const t = title();
    if (!force && c && c.cmds === sent.cmds && t === sent.title && ki.calib === sent.calib && qr === sent.qr) return;
    const pts = [];
    const cmds = c ? c.cmds : [];
    lidx = new Int32Array(cmds.length + 1);
    let k = 0;
    for (let i = 0; i < cmds.length; i++) {
      lidx[i] = k;
      if (cmds[i].t === 'l') { pts.push([Math.round(cmds[i].x), Math.round(cmds[i].y), cmds[i].pen === 'down' ? 1 : 0]); k++; }
    }
    lidx[cmds.length] = k;
    pts.unshift([0, 0, 0]);                          // Startpunkt
    sent = { cmds: c ? c.cmds : null, title: t, calib: ki.calib, qr };
    ch.postMessage({ type: 'scene', pts, work: { w: S.workW, h: S.workH }, calib: ki.calib || null, title: t, qr,
      event: ($('olGreeting').value || '').trim() || 'KI-Porträt' });
  }

  function sendProgress() {
    const j = app.state.job;
    let m = { type: 'progress', done: 0, total: 0, running: false, finished: false, paused: false, eta: '' };
    if (j && lidx && j.cmds === sent.cmds) {
      const el = performance.now() - j.t0 - j.pausedMs, rem = Math.max(0, j.totalMs - j.doneMs);
      const fac = j.doneMs > 8000 ? Math.min(4, Math.max(0.25, el / j.doneMs)) : 1;
      const min = Math.round(rem * fac / 60000);
      m = { type: 'progress', done: lidx[Math.min(j.index, lidx.length - 1)] + 1, total: lidx[lidx.length - 1] + 1,
        running: !!j.running, finished: !!j.finished, paused: !!j.paused, eta: min < 1 ? 'unter 1 min' : `ca. ${min} min`,
        pos: j.running ? [app.state.pos.x, app.state.pos.y] : null };
    }
    const key = JSON.stringify(m);
    if (key !== lastProg) { lastProg = key; ch.postMessage(m); }
  }

  ch.onmessage = e => { if (e.data && e.data.type === 'hello') { sendScene(true); lastProg = ''; sendProgress(); } };
  setInterval(() => { sendScene(false); sendProgress(); }, 250);
  $('btnBeamer').addEventListener('click', () => {
    const w = window.open('beamer.html', 'plotlet-beamer', 'popup,width=1280,height=760');
    if (!w) app.toast('Popup blockiert – bitte Popups für diese Seite erlauben', true);
    else app.toast('Beamer-Fenster auf den Beamer ziehen und F11 drücken');
  });
})();
