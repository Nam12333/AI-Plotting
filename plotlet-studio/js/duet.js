// Mensch + KI zeichnen gemeinsam: Besucher kritzelt auf die Karte, die KI ergänzt passgenau auf demselben Papier.
(function () {
  const app = PL.app, camera = PL.camera, ki = PL.ki, S = app.S;
  const $ = id => document.getElementById(id);
  const IDEAS = [
    ['🐱 Katze', 'a cute cat'], ['🐶 Hund', 'a funny dog'], ['👾 Monster', 'a friendly monster'], ['🌸 Blume', 'a flower in a pot'],
    ['🚀 Rakete', 'a rocket flying through space'], ['🏠 Haus', 'a cozy little house'], ['🐉 Drache', 'a little dragon'],
    ['🤖 Roboter', 'a cute robot'], ['🎁 Überraschung', '']
  ];
  let idea = IDEAS[0][1];

  function chips() {
    $('duetChips').innerHTML = IDEAS.map(([l, p], i) => `<button class="chipbtn${p === idea && !$('duetPrompt').value ? ' on' : ''}" data-i="${i}">${l}</button>`).join('');
    $('duetChips').querySelectorAll('button').forEach(b => b.addEventListener('click', () => {
      idea = IDEAS[+b.dataset.i][1]; $('duetPrompt').value = ''; chips();
    }));
  }

  async function run() {
    if (!ki.needServer()) return;
    if (!ki.calib) { app.toast('Erst die Kamera kalibrieren (Zuschauen & korrigieren → Karte erkennen)', true); return; }
    if (app.jobActive()) { app.toast('Der Plotter zeichnet gerade', true); return; }
    const btn = $('btnDuet');
    ki.busy(btn, true, 'KI schaut sich die Skizze an …');
    $('duetInfo').textContent = '';
    try {
      await ki.startCamera();
      const img = await camera.grabFresh({ delay: 300 });
      const prompt = ($('duetPrompt').value || '').trim() || idea;
      const r = await ki.api('/api/duet', {
        image: img.dataURL, corners: ki.calib, work_w: S.workW, work_h: S.workH, margin: S.margin,
        steps_per_mm: S.stepsPerMm, pen_mm: S.penWidth, prompt, strength: parseFloat($('duetStrength').value),
        n: 4, seed: Math.floor(Math.random() * 1e6)
      });
      const names = ['dezent', 'mehr', 'viel', 'wild'];
      $('duetGrid').innerHTML = r.variants.map((v, i) => `<button data-i="${i}" title="Diese Ergänzung zeichnen"><img src="${v.preview}" alt=""><span>${names[i] || i + 1} · ${v.lines} Linien</span></button>`).join('');
      $('duetGrid').querySelectorAll('button').forEach(b => b.addEventListener('click', () => {
        const v = r.variants[+b.dataset.i];
        if (!v.polys.length) { app.toast('Diese Variante ergänzt nichts – eine andere wählen', true); return; }
        if (!app.isConnected()) { app.toast('Bitte zuerst den Plotter verbinden', true); return; }
        $('duetGrid').querySelectorAll('button').forEach(x => x.classList.toggle('picked', x === b));
        app.plotPolys(v.polys, `KI ergänzt (${names[+b.dataset.i]})`);
        $('duetInfo').textContent = 'Der Plotter ergänzt die Zeichnung …';
      }));
      $('duetInfo').textContent = `Blau = was die KI ergänzen würde (${(r.ms / 1000).toFixed(1).replace('.', ',')} s). Variante antippen, um sie zu zeichnen.`;
    } catch (e) { app.toast('Mensch + KI: ' + e.message, true); $('duetInfo').textContent = e.message; }
    finally { ki.busy(btn, false); }
  }

  chips();
  $('duetPrompt').addEventListener('input', chips);
  $('btnDuet').addEventListener('click', run);
})();
