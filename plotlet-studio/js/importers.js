// Importer: SVG, .hlr.svg, JSON-Polylinien, Text (Hershey), Bild-Schraffur, Muster
var PL = window.PL || (window.PL = {});

PL.importers = (function () {
  const geo = PL.geo;

  /* ---------------------------------------------------------------- SVG-Pfade */

  // Zerlegt einen d-String in Befehle mit absoluten Koordinaten und tastet sie ab.
  function flattenPath(d, tol) {
    const subpaths = [];
    let i = 0;
    const s = d;
    const isSep = c => c === ' ' || c === ',' || c === '\n' || c === '\t' || c === '\r';
    function skip() { while (i < s.length && isSep(s[i])) i++; }
    function num() {
      skip();
      const m = /^[-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?/.exec(s.slice(i, i + 40));
      if (!m) return null;
      i += m[0].length;
      return parseFloat(m[0]);
    }
    function flag() {
      skip();
      const c = s[i];
      if (c === '0' || c === '1') { i++; return c === '1'; }
      return null;
    }
    function hasNum() { skip(); return i < s.length && /[-+.\d]/.test(s[i]); }

    let cx = 0, cy = 0, sx = 0, sy = 0;   // aktueller Punkt, Startpunkt des Teilpfads
    let lc = null, lq = null;             // letzte Kontrollpunkte für S / T
    let cur = null, closed = false;
    const begin = (x, y) => { finish(); cur = [[x, y]]; closed = false; sx = x; sy = y; };
    const finish = () => { if (cur && cur.length) subpaths.push({ pts: cur, closed }); cur = null; };
    const lineTo = (x, y) => { if (!cur) begin(cx, cy); cur.push([x, y]); };

    function cubic(x1, y1, x2, y2, x, y) {
      const rec = (ax, ay, bx, by, ccx, ccy, dx, dy, depth) => {
        const ux = 3 * bx - 2 * ax - dx, uy = 3 * by - 2 * ay - dy;
        const vx = 3 * ccx - 2 * dx - ax, vy = 3 * ccy - 2 * dy - ay;
        const f = Math.max(ux * ux, vx * vx) + Math.max(uy * uy, vy * vy);
        if (depth > 14 || f <= 16 * tol * tol) { lineTo(dx, dy); return; }
        const abx = (ax + bx) / 2, aby = (ay + by) / 2, bcx = (bx + ccx) / 2, bcy = (by + ccy) / 2;
        const cdx = (ccx + dx) / 2, cdy = (ccy + dy) / 2;
        const abcx = (abx + bcx) / 2, abcy = (aby + bcy) / 2, bcdx = (bcx + cdx) / 2, bcdy = (bcy + cdy) / 2;
        const mx = (abcx + bcdx) / 2, my = (abcy + bcdy) / 2;
        rec(ax, ay, abx, aby, abcx, abcy, mx, my, depth + 1);
        rec(mx, my, bcdx, bcdy, cdx, cdy, dx, dy, depth + 1);
      };
      rec(cx, cy, x1, y1, x2, y2, x, y, 0);
    }
    function quad(x1, y1, x, y) {
      cubic(cx + 2 / 3 * (x1 - cx), cy + 2 / 3 * (y1 - cy), x + 2 / 3 * (x1 - x), y + 2 / 3 * (y1 - y), x, y);
    }
    function arc(rx, ry, phi, large, sweep, x, y) {
      if (rx === 0 || ry === 0) { lineTo(x, y); return; }
      rx = Math.abs(rx); ry = Math.abs(ry);
      const p = phi * Math.PI / 180, cp = Math.cos(p), sp = Math.sin(p);
      const dx2 = (cx - x) / 2, dy2 = (cy - y) / 2;
      const x1p = cp * dx2 + sp * dy2, y1p = -sp * dx2 + cp * dy2;
      const lam = (x1p * x1p) / (rx * rx) + (y1p * y1p) / (ry * ry);
      if (lam > 1) { rx *= Math.sqrt(lam); ry *= Math.sqrt(lam); }
      const num_ = rx * rx * ry * ry - rx * rx * y1p * y1p - ry * ry * x1p * x1p;
      const den = rx * rx * y1p * y1p + ry * ry * x1p * x1p;
      let co = Math.sqrt(Math.max(0, num_ / den));
      if (large === sweep) co = -co;
      const cxp = co * rx * y1p / ry, cyp = -co * ry * x1p / rx;
      const ccx = cp * cxp - sp * cyp + (cx + x) / 2, ccy = sp * cxp + cp * cyp + (cy + y) / 2;
      const ang = (ux, uy, vx, vy) => {
        const a = Math.atan2(ux * vy - uy * vx, ux * vx + uy * vy);
        return a;
      };
      const t1 = ang(1, 0, (x1p - cxp) / rx, (y1p - cyp) / ry);
      let dt = ang((x1p - cxp) / rx, (y1p - cyp) / ry, (-x1p - cxp) / rx, (-y1p - cyp) / ry);
      if (!sweep && dt > 0) dt -= 2 * Math.PI;
      if (sweep && dt < 0) dt += 2 * Math.PI;
      const r = Math.max(rx, ry);
      const step = 2 * Math.acos(Math.max(-1, Math.min(1, 1 - tol / r))) || 0.1;
      const n = Math.max(2, Math.ceil(Math.abs(dt) / step));
      for (let k = 1; k <= n; k++) {
        const t = t1 + dt * k / n;
        const ex = rx * Math.cos(t), ey = ry * Math.sin(t);
        lineTo(k === n ? x : cp * ex - sp * ey + ccx, k === n ? y : sp * ex + cp * ey + ccy);
      }
    }

    let cmd = null;
    while (true) {
      skip();
      if (i >= s.length) break;
      const c = s[i];
      if (/[A-Za-z]/.test(c)) { cmd = c; i++; }
      else if (!cmd) { i++; continue; }
      const rel = cmd === cmd.toLowerCase();
      const C = cmd.toUpperCase();
      const ox = rel ? cx : 0, oy = rel ? cy : 0;
      if (C === 'Z') {
        if (cur) { closed = true; lineTo(sx, sy); }
        finish();
        cx = sx; cy = sy; lc = lq = null;
        continue;
      }
      if (!hasNum()) { if (C !== 'Z') cmd = null; continue; }
      if (C === 'M') {
        const x = num() + ox, y = num() + oy;
        begin(x, y); cx = x; cy = y; lc = lq = null;
        cmd = rel ? 'l' : 'L';
      } else if (C === 'L') {
        const x = num() + ox, y = num() + oy;
        lineTo(x, y); cx = x; cy = y; lc = lq = null;
      } else if (C === 'H') {
        const x = num() + ox; lineTo(x, cy); cx = x; lc = lq = null;
      } else if (C === 'V') {
        const y = num() + oy; lineTo(cx, y); cy = y; lc = lq = null;
      } else if (C === 'C') {
        const x1 = num() + ox, y1 = num() + oy, x2 = num() + ox, y2 = num() + oy, x = num() + ox, y = num() + oy;
        if (!cur) begin(cx, cy);
        cubic(x1, y1, x2, y2, x, y); lc = [x2, y2]; lq = null; cx = x; cy = y;
      } else if (C === 'S') {
        const x1 = lc ? 2 * cx - lc[0] : cx, y1 = lc ? 2 * cy - lc[1] : cy;
        const x2 = num() + ox, y2 = num() + oy, x = num() + ox, y = num() + oy;
        if (!cur) begin(cx, cy);
        cubic(x1, y1, x2, y2, x, y); lc = [x2, y2]; lq = null; cx = x; cy = y;
      } else if (C === 'Q') {
        const x1 = num() + ox, y1 = num() + oy, x = num() + ox, y = num() + oy;
        if (!cur) begin(cx, cy);
        quad(x1, y1, x, y); lq = [x1, y1]; lc = null; cx = x; cy = y;
      } else if (C === 'T') {
        const x1 = lq ? 2 * cx - lq[0] : cx, y1 = lq ? 2 * cy - lq[1] : cy;
        const x = num() + ox, y = num() + oy;
        if (!cur) begin(cx, cy);
        quad(x1, y1, x, y); lq = [x1, y1]; lc = null; cx = x; cy = y;
      } else if (C === 'A') {
        const rx = num(), ry = num(), phi = num(), la = flag(), sw = flag();
        const x = num() + ox, y = num() + oy;
        if (!cur) begin(cx, cy);
        arc(rx, ry, phi, la, sw, x, y); cx = x; cy = y; lc = lq = null;
      } else { i++; }
      if (Number.isNaN(cx) || Number.isNaN(cy)) break;
    }
    finish();
    return subpaths;
  }

  function shapeToD(el) {
    const n = a => parseFloat(el.getAttribute(a)) || 0;
    switch (el.tagName.toLowerCase()) {
      case 'path': return { d: el.getAttribute('d') || '' };
      case 'line': return { d: `M${n('x1')},${n('y1')}L${n('x2')},${n('y2')}` };
      case 'polyline':
      case 'polygon': {
        const v = (el.getAttribute('points') || '').trim().split(/[\s,]+/).map(parseFloat);
        if (v.length < 4) return null;
        let d = `M${v[0]},${v[1]}`;
        for (let k = 2; k + 1 < v.length; k += 2) d += `L${v[k]},${v[k + 1]}`;
        if (el.tagName.toLowerCase() === 'polygon') d += 'Z';
        return { d };
      }
      case 'rect': {
        const x = n('x'), y = n('y'), w = n('width'), h = n('height');
        if (w <= 0 || h <= 0) return null;
        let rx = el.hasAttribute('rx') ? n('rx') : n('ry'), ry = el.hasAttribute('ry') ? n('ry') : rx;
        rx = Math.min(rx, w / 2); ry = Math.min(ry, h / 2);
        if (!rx || !ry) return { d: `M${x},${y}H${x + w}V${y + h}H${x}Z` };
        return { d: `M${x + rx},${y}H${x + w - rx}A${rx},${ry} 0 0 1 ${x + w},${y + ry}V${y + h - ry}A${rx},${ry} 0 0 1 ${x + w - rx},${y + h}H${x + rx}A${rx},${ry} 0 0 1 ${x},${y + h - ry}V${y + ry}A${rx},${ry} 0 0 1 ${x + rx},${y}Z` };
      }
      case 'circle':
      case 'ellipse': {
        const cx = n('cx'), cy = n('cy');
        const rx = el.tagName.toLowerCase() === 'circle' ? n('r') : n('rx');
        const ry = el.tagName.toLowerCase() === 'circle' ? n('r') : n('ry');
        if (rx <= 0 || ry <= 0) return null;
        return { d: `M${cx - rx},${cy}A${rx},${ry} 0 1 0 ${cx + rx},${cy}A${rx},${ry} 0 1 0 ${cx - rx},${cy}Z` };
      }
    }
    return null;
  }

  // Ersetzt <use> durch Kopien des referenzierten Elements
  function expandUse(root) {
    for (let pass = 0; pass < 5; pass++) {
      const uses = root.querySelectorAll('use');
      if (!uses.length) return;
      uses.forEach(u => {
        const href = u.getAttribute('href') || u.getAttributeNS('http://www.w3.org/1999/xlink', 'href');
        const ref = href && href.startsWith('#') ? root.querySelector('[id="' + href.slice(1).replace(/"/g, '') + '"]') : null;
        const g = document.createElementNS('http://www.w3.org/2000/svg', 'g');
        const tx = parseFloat(u.getAttribute('x')) || 0, ty = parseFloat(u.getAttribute('y')) || 0;
        g.setAttribute('transform', (u.getAttribute('transform') || '') + ` translate(${tx},${ty})`);
        for (const a of ['fill', 'stroke', 'style', 'class']) if (u.hasAttribute(a)) g.setAttribute(a, u.getAttribute(a));
        if (ref) {
          const c = ref.cloneNode(true);
          c.removeAttribute('id');
          if (c.tagName.toLowerCase() === 'symbol') {
            const gg = document.createElementNS('http://www.w3.org/2000/svg', 'g');
            while (c.firstChild) gg.appendChild(c.firstChild);
            g.appendChild(gg);
          } else g.appendChild(c);
        }
        u.parentNode.replaceChild(g, u);
      });
    }
  }

  function parseSVG(text, opts) {
    const doc = new DOMParser().parseFromString(text, 'image/svg+xml');
    const err = doc.querySelector('parsererror');
    const src = doc.documentElement;
    if (err || src.tagName.toLowerCase() !== 'svg') throw new Error('Ungültige SVG-Datei');
    // Das SVG muss im Dokument hängen, damit Transformationen und Styles ausgewertet werden.
    const host = document.createElement('div');
    host.style.cssText = 'position:absolute;left:-100000px;top:0;width:1000px;height:1000px;opacity:0;pointer-events:none';
    const svg = document.importNode(src, true);
    host.appendChild(svg);
    document.body.appendChild(host);
    const warnings = [];
    try {
      expandUse(svg);
      const rootInv = svg.getScreenCTM().inverse();
      const vb = svg.viewBox && svg.viewBox.baseVal && svg.viewBox.baseVal.width ? svg.viewBox.baseVal : null;
      let size = vb ? Math.max(vb.width, vb.height) : 0;
      if (!size) { try { const b = svg.getBBox(); size = Math.max(b.width, b.height); } catch (e) { size = 1000; } }
      const tolRoot = Math.max(size, 1e-6) / 4000;
      const shapes = [];
      const skipTags = new Set(['defs', 'clippath', 'mask', 'symbol', 'marker', 'pattern', 'lineargradient', 'radialgradient', 'filter', 'metadata', 'style', 'script', 'title', 'desc']);
      let textCount = 0, imageCount = 0;
      const walk = el => {
        const tag = el.tagName.toLowerCase();
        if (skipTags.has(tag)) return;
        if (tag === 'text') { textCount++; return; }
        if (tag === 'image') { imageCount++; return; }
        const cs = getComputedStyle(el);
        if (cs.display === 'none') return;
        const sd = shapeToD(el);
        if (sd && cs.visibility !== 'hidden') {
          const m = rootInv.multiply(el.getScreenCTM());
          const sc = Math.sqrt(Math.abs(m.a * m.d - m.b * m.c)) || 1;
          const filled = cs.fill && cs.fill !== 'none' && parseFloat(cs.fillOpacity) !== 0 && parseFloat(cs.opacity) !== 0;
          const stroked = cs.stroke && cs.stroke !== 'none';
          for (const sp of flattenPath(sd.d, tolRoot / sc)) {
            const pts = sp.pts.map(([x, y]) => [m.a * x + m.c * y + m.e, m.b * x + m.d * y + m.f]);
            if (sp.closed && pts.length > 1) pts.pop();
            shapes.push({ pts, closed: sp.closed, filled: !!filled, stroked });
          }
        }
        for (const c of el.children) walk(c);
      };
      walk(svg);
      if (textCount) warnings.push(`${textCount} Text-Element(e) ignoriert – in Inkscape/Illustrator vorher „in Pfade umwandeln“.`);
      if (imageCount) warnings.push(`${imageCount} eingebettete(s) Bild(er) ignoriert – nutze den Bild-Import für Schraffur.`);
      let polys;
      if (opts && opts.occlude) {
        polys = geo.hiddenLineRemoval(shapes);
      } else {
        polys = shapes.map(s => s.closed ? s.pts.concat([s.pts[0]]) : s.pts);
      }
      polys = polys.filter(p => p.length > 1 || (p.length === 1));
      return { polys, warnings };
    } finally {
      document.body.removeChild(host);
    }
  }

  /* ---------------------------------------------------------------- HLR-SVG */

  function parseHLR(text) {
    const shapes = [];
    for (const raw of text.split('\n')) {
      const line = raw.trim();
      if (!line.startsWith('M')) continue;
      const closed = /z\s*$/i.test(line);
      const v = line.replace(/^M/, '').replace(/z\s*$/i, '').trim().split(/[\s,]+/).map(parseFloat).filter(x => !Number.isNaN(x));
      const pts = [];
      for (let k = 0; k + 1 < v.length; k += 2) pts.push([v[k], v[k + 1]]);
      if (pts.length < 2) continue;
      shapes.push(closed ? { pts, closed: true, filled: true, stroked: false } : { pts, closed: false, filled: false });
    }
    return { polys: geo.hiddenLineRemoval(shapes), warnings: [] };
  }

  /* ---------------------------------------------------------------- JSON */

  function parseJSON(text) {
    const data = JSON.parse(text);
    let polys = data;
    if (data && !Array.isArray(data) && Array.isArray(data.polylines)) polys = data.polylines;
    if (!Array.isArray(polys)) throw new Error('Erwartet: [[[x,y],[x,y],…],…]');
    // Auch eine einzelne Polylinie [[x,y],…] akzeptieren
    if (polys.length && Array.isArray(polys[0]) && typeof polys[0][0] === 'number') polys = [polys];
    polys = polys.filter(Array.isArray).map(p => p.filter(q => Array.isArray(q) && q.length >= 2 && isFinite(q[0]) && isFinite(q[1])).map(q => [+q[0], +q[1]])).filter(p => p.length);
    return { polys, warnings: [] };
  }

  /* ---------------------------------------------------------------- Text */

  // Hershey-Glyphe: Einheiten mit Grundlinie bei y=9, Versalhöhe 21, x-Höhe 9
  function glyph(ch) {
    const code = ch.charCodeAt(0);
    if (code < 33 || code >= HF_OFFS.length) return null;
    const offs = HF_OFFS[code];
    const n = HF_DATA[offs], w = HF_DATA[offs + 1];
    const out = [];
    for (let k = 0; k < n; k++) {
      const x = HF_DATA[offs + 2 + 2 * k], y = HF_DATA[offs + 3 + 2 * k];
      if (x === 32 && y === 82) { out.push([]); continue; }
      if (!out.length) out.push([]);
      out[out.length - 1].push([x - 82, y - 82]);
    }
    return { strokes: out.filter(s => s.length), w };
  }

  // Zusammengesetzte Zeichen für Umlaute & Co.
  const COMPOSE = {
    'ä': ['a', 'uml', -4], 'ö': ['o', 'uml', -4], 'ü': ['u', 'uml', -4],
    'Ä': ['A', 'uml', -15], 'Ö': ['O', 'uml', -15], 'Ü': ['U', 'uml', -15],
    'é': ['e', 'acute', -4], 'è': ['e', 'grave', -4], 'à': ['a', 'grave', -4], 'á': ['a', 'acute', -4],
    'É': ['E', 'acute', -15], 'ê': ['e', 'circ', -4], 'ô': ['o', 'circ', -4], 'â': ['a', 'circ', -4],
    'ñ': ['n', 'tilde', -4], 'ç': ['c', 'cedil', 0]
  };
  const SUBST = { 'ß': 'ss', '„': '"', '“': '"', '”': '"', '‚': ',', '‘': "'", '’': "'", '–': '-', '—': '-', '…': '...', '€': 'EUR', '°': 'o', '\t': '    ' };

  function composedGlyph(ch) {
    const c = COMPOSE[ch];
    if (!c) return glyph(ch);
    const base = glyph(c[0]);
    if (!base) return null;
    let xs = [];
    for (const s of base.strokes) for (const p of s) xs.push(p[0]);
    const mid = (Math.min(...xs) + Math.max(...xs)) / 2, y = c[2];
    const strokes = base.strokes.slice();
    const dot = (x, yy) => [[x - 0.5, yy - 0.5], [x + 0.5, yy - 0.5], [x + 0.5, yy + 0.5], [x - 0.5, yy + 0.5], [x - 0.5, yy - 0.5]];
    if (c[1] === 'uml') { strokes.push(dot(mid - 3, y), dot(mid + 3, y)); }
    else if (c[1] === 'acute') strokes.push([[mid - 1, y + 1], [mid + 2, y - 3]]);
    else if (c[1] === 'grave') strokes.push([[mid + 1, y + 1], [mid - 2, y - 3]]);
    else if (c[1] === 'circ') strokes.push([[mid - 3, y + 1], [mid, y - 2], [mid + 3, y + 1]]);
    else if (c[1] === 'tilde') strokes.push([[mid - 4, y], [mid - 2, y - 2], [mid + 2, y], [mid + 4, y - 2]]);
    else if (c[1] === 'cedil') strokes.push([[mid, 9], [mid + 2, 11], [mid, 13], [mid - 2, 12]]);
    return { strokes, w: base.w };
  }

  // Liefert Polylinien in Font-Einheiten (Versalhöhe = 21)
  function textToPolys(text, o) {
    o = Object.assign({ align: 'left', lineHeight: 1.6, tracking: 0 }, o || {});
    let t = text.replace(/\r\n?/g, '\n');
    t = t.replace(/[ß„“”‚‘’–—…€°\t]/g, c => SUBST[c]);
    const lines = t.split('\n');
    const lineH = 21 * o.lineHeight;
    const laid = [];
    let maxW = 0;
    for (const line of lines) {
      let x = 0;
      const strokes = [];
      for (const ch of line) {
        if (ch === ' ') { x += 10 + o.tracking; continue; }
        const g = composedGlyph(ch) || composedGlyph('?');
        if (!g) continue;
        for (const s of g.strokes) strokes.push(s.map(([gx, gy]) => [gx + x, gy]));
        x += g.w + o.tracking;
      }
      laid.push({ strokes, w: Math.max(0, x - o.tracking) });
      maxW = Math.max(maxW, x);
    }
    const out = [];
    laid.forEach((l, li) => {
      const dx = o.align === 'center' ? (maxW - l.w) / 2 : o.align === 'right' ? maxW - l.w : 0;
      for (const s of l.strokes) out.push(s.map(([x, y]) => [x + dx, y + li * lineH]));
    });
    return out;
  }

  /* ---------------------------------------------------------------- Bilder & Portraits */

  function loadImageGray(dataURL, maxDim) {
    return new Promise((resolve, reject) => {
      const img = new Image();
      img.onload = () => {
        const s = Math.min(1, maxDim / Math.max(img.width, img.height));
        const w = Math.max(1, Math.round(img.width * s)), h = Math.max(1, Math.round(img.height * s));
        const c = document.createElement('canvas');
        c.width = w; c.height = h;
        const ctx = c.getContext('2d');
        ctx.fillStyle = '#fff'; ctx.fillRect(0, 0, w, h);
        ctx.drawImage(img, 0, 0, w, h);
        const d = ctx.getImageData(0, 0, w, h).data;
        const g = new Float32Array(w * h);
        for (let k = 0; k < w * h; k++) g[k] = (0.299 * d[4 * k] + 0.587 * d[4 * k + 1] + 0.114 * d[4 * k + 2]) / 255;
        resolve({ w, h, g });
      };
      img.onerror = () => reject(new Error('Bild konnte nicht geladen werden'));
      img.src = dataURL;
    });
  }

  // Bereitet das Graustufenbild auf: Tonwertkorrektur, Kontrast, Gamma, Invertieren, ovale Maske.
  // Ergebnis: 0 = schwarz, 1 = weiß
  function prepGray(gray, o) {
    const { w, h, g } = gray;
    const out = new Float32Array(w * h);
    let lo = 0, hi = 1;
    if (o.autoLevel !== false) {
      const sample = [];
      const step = Math.max(1, Math.floor(g.length / 20000));
      for (let k = 0; k < g.length; k += step) sample.push(g[k]);
      sample.sort((a, b) => a - b);
      lo = sample[Math.floor(sample.length * 0.02)];
      hi = sample[Math.floor(sample.length * 0.98)];
      if (hi - lo < 0.05) { lo = 0; hi = 1; }
    }
    const contrast = o.contrast || 1, gamma = o.gamma || 1;
    for (let y = 0; y < h; y++) for (let x = 0; x < w; x++) {
      const k = y * w + x;
      let v = (g[k] - lo) / (hi - lo);
      v = (v - 0.5) * contrast + 0.5;
      v = Math.pow(Math.min(1, Math.max(0, v)), gamma);
      if (o.invert) v = 1 - v;
      if (o.mask) {
        const dx = (x - w / 2) / (w * 0.46), dy = (y - h / 2) / (h * 0.49), d = Math.hypot(dx, dy);
        if (d > 1) v = 1;
        else if (d > 0.82) v += (1 - v) * (d - 0.82) / 0.18;
      }
      out[k] = v;
    }
    return { w, h, g: out };
  }

  function blur(g, w, h, sigma) {
    if (sigma <= 0.1) return g.slice();
    const r = Math.ceil(sigma * 2.5), ker = [];
    let sum = 0;
    for (let i = -r; i <= r; i++) { const v = Math.exp(-i * i / (2 * sigma * sigma)); ker.push(v); sum += v; }
    for (let i = 0; i < ker.length; i++) ker[i] /= sum;
    const tmp = new Float32Array(w * h), out = new Float32Array(w * h);
    for (let y = 0; y < h; y++) for (let x = 0; x < w; x++) {
      let s = 0;
      for (let i = -r; i <= r; i++) s += ker[i + r] * g[y * w + Math.min(w - 1, Math.max(0, x + i))];
      tmp[y * w + x] = s;
    }
    for (let y = 0; y < h; y++) for (let x = 0; x < w; x++) {
      let s = 0;
      for (let i = -r; i <= r; i++) s += ker[i + r] * tmp[Math.min(h - 1, Math.max(0, y + i)) * w + x];
      out[y * w + x] = s;
    }
    return out;
  }

  // Canny-Kantenerkennung -> Kantenpixel-Maske
  function canny(gp, sigma, detail) {
    const { w, h } = gp;
    const b = blur(gp.g, w, h, sigma);
    const mag = new Float32Array(w * h), dir = new Uint8Array(w * h);
    let maxM = 0;
    for (let y = 1; y < h - 1; y++) for (let x = 1; x < w - 1; x++) {
      const p = (dx, dy) => b[(y + dy) * w + x + dx];
      const gx = -p(-1, -1) - 2 * p(-1, 0) - p(-1, 1) + p(1, -1) + 2 * p(1, 0) + p(1, 1);
      const gy = -p(-1, -1) - 2 * p(0, -1) - p(1, -1) + p(-1, 1) + 2 * p(0, 1) + p(1, 1);
      const m = Math.hypot(gx, gy), k = y * w + x;
      mag[k] = m; if (m > maxM) maxM = m;
      let a = Math.atan2(gy, gx) * 180 / Math.PI; if (a < 0) a += 180;
      dir[k] = a < 22.5 || a >= 157.5 ? 0 : a < 67.5 ? 1 : a < 112.5 ? 2 : 3;
    }
    // Nicht-Maximum-Unterdrückung
    const nms = new Float32Array(w * h);
    const off = [[1, 0], [1, 1], [0, 1], [-1, 1]];
    for (let y = 1; y < h - 1; y++) for (let x = 1; x < w - 1; x++) {
      const k = y * w + x, m = mag[k], [ox, oy] = off[dir[k]];
      if (m >= mag[k + oy * w + ox] && m >= mag[k - oy * w - ox]) nms[k] = m;
    }
    // Hysterese: Detail 0..1 -> Schwellwerte
    const high = maxM * (0.38 - 0.33 * detail), low = high * 0.45;
    const edge = new Uint8Array(w * h), stack = [];
    for (let k = 0; k < w * h; k++) if (nms[k] >= high && !edge[k]) {
      edge[k] = 1; stack.push(k);
      while (stack.length) {
        const q = stack.pop(), qx = q % w, qy = (q - qx) / w;
        for (let dy = -1; dy <= 1; dy++) for (let dx = -1; dx <= 1; dx++) {
          const nx = qx + dx, ny = qy + dy;
          if (nx < 0 || ny < 0 || nx >= w || ny >= h) continue;
          const n = ny * w + nx;
          if (!edge[n] && nms[n] >= low) { edge[n] = 1; stack.push(n); }
        }
      }
    }
    return edge;
  }

  // Verfolgt Kantenpixel zu Polylinien
  function traceEdges(edge, w, h, minLen) {
    const used = new Uint8Array(w * h);
    const N = [[1, 0], [1, 1], [0, 1], [-1, 1], [-1, 0], [-1, -1], [0, -1], [1, -1]];
    const neighbors = k => {
      const x = k % w, y = (k - x) / w, out = [];
      for (const [dx, dy] of N) {
        const nx = x + dx, ny = y + dy;
        if (nx >= 0 && ny >= 0 && nx < w && ny < h && edge[ny * w + nx]) out.push(ny * w + nx);
      }
      return out;
    };
    const walk = (start, chain) => {
      let cur = start, px = null, py = null;
      while (true) {
        const x = cur % w, y = (cur - x) / w;
        let best = -1, bs = -Infinity;
        for (const n of neighbors(cur)) {
          if (used[n]) continue;
          const nx = n % w, ny = (n - nx) / w;
          // Geradeaus bevorzugen, direkte Nachbarn vor diagonalen
          const s = px == null ? 0 : (x - px) * (nx - x) + (y - py) * (ny - y);
          const diag = (nx !== x && ny !== y) ? -0.1 : 0;
          if (s + diag > bs) { bs = s + diag; best = n; }
        }
        if (best < 0) break;
        used[best] = 1; chain.push(best);
        px = x; py = y; cur = best;
      }
    };
    const polys = [];
    const run = k => {
      used[k] = 1;
      const fwd = [k]; walk(k, fwd);
      const back = []; walk(k, back);
      const chain = back.reverse().concat(fwd);
      if (chain.length < minLen) return;
      let pts = chain.map(q => { const x = q % w; return [x + 0.5, (q - x) / w + 0.5]; });
      // Glätten (gleitender Mittelwert), Enden bleiben
      for (let pass = 0; pass < 2; pass++) {
        const s = pts.map(p => p.slice());
        for (let i = 1; i < pts.length - 1; i++) {
          s[i][0] = (pts[i - 1][0] + 2 * pts[i][0] + pts[i + 1][0]) / 4;
          s[i][1] = (pts[i - 1][1] + 2 * pts[i][1] + pts[i + 1][1]) / 4;
        }
        pts = s;
      }
      polys.push(geo.simplify(pts, 0.35));
    };
    // Zuerst an Linienenden beginnen, dann geschlossene Schleifen
    for (let k = 0; k < w * h; k++) if (edge[k] && !used[k] && neighbors(k).length === 1) run(k);
    for (let k = 0; k < w * h; k++) if (edge[k] && !used[k]) run(k);
    return polys;
  }

  // Schraffur: dunklere Bereiche bekommen mehr Lagen in verschiedenen Winkeln. Ergebnis in Pixel-Einheiten.
  function hatchImage(gp, o) {
    o = Object.assign({ lines: 90, levels: 3, thrScale: 1 }, o || {});
    const { w, h, g } = gp;
    const val = (x, y) => g[Math.min(h - 1, Math.max(0, y | 0)) * w + Math.min(w - 1, Math.max(0, x | 0))];
    const spacing = Math.max(w, h) / o.lines;
    const angles = [45, -45, 0, 90];
    const out = [];
    const minLen = spacing * 0.6;
    for (let L = 0; L < o.levels; L++) {
      const thr = (1 - (L + 1) / (o.levels + 1)) * o.thrScale;
      const a = angles[L % 4] * Math.PI / 180;
      const dx = Math.cos(a), dy = Math.sin(a);   // Linienrichtung
      const nx = -dy, ny = dx;                   // Normale
      const cx = w / 2, cy = h / 2, R = Math.hypot(w, h) / 2;
      // Stufen leicht versetzen, damit sich Linien nicht decken
      const off = (L * spacing) / o.levels;
      let row = 0;
      for (let t = -R + off; t <= R; t += spacing, row++) {
        const segs = [];
        let cur = null;
        for (let u = -R; u <= R; u += 0.5) {
          const x = cx + nx * t + dx * u, y = cy + ny * t + dy * u;
          const inside = x >= 0 && y >= 0 && x < w && y < h;
          const dark = inside && val(x, y) < thr;
          if (dark) { if (!cur) cur = [[x, y]]; else cur[1] = [x, y]; }
          else if (cur) { segs.push(cur); cur = null; }
        }
        if (cur) segs.push(cur);
        const keep = segs.filter(s => s.length === 2 && Math.hypot(s[1][0] - s[0][0], s[1][1] - s[0][1]) >= minLen);
        if (row % 2) { keep.reverse(); keep.forEach(s => s.reverse()); }
        out.push(...keep);
      }
    }
    return out;
  }

  // Mittlere Dunkelheit (0 hell .. 1 dunkel) in einem kleinen Fenster
  function darkness(gp, x, y, r) {
    const { w, h, g } = gp;
    let s = 0, n = 0;
    for (let yy = Math.floor(y - r); yy <= y + r; yy++) for (let xx = Math.floor(x - r); xx <= x + r; xx++) {
      if (xx < 0 || yy < 0 || xx >= w || yy >= h) { s += 1; n++; continue; }
      s += g[yy * w + xx]; n++;
    }
    return 1 - s / n;
  }

  // Wellenlinien: eine durchgehende Linie in Zeilen, Ausschlag und Frequenz folgen der Dunkelheit
  function squiggle(gp, o) {
    const { w, h } = gp;
    const rows = Math.max(5, Math.round(o.lines * h / Math.max(w, h)));
    const sp = h / rows, amp = sp * 0.5 * (o.amp || 1);
    const pts = [];
    for (let r = 0; r < rows; r++) {
      const y0 = (r + 0.5) * sp, ltr = r % 2 === 0;
      let phase = 0;
      for (let i = 0; i <= w / 0.4; i++) {
        const x = ltr ? i * 0.4 : w - i * 0.4;
        const d = darkness(gp, x, y0, sp * 0.35);
        const dd = d < 0.06 ? 0 : d;
        phase += 0.4 * (2 * Math.PI) / (sp * (1.4 - 0.9 * dd));
        pts.push([x, y0 + amp * dd * Math.sin(phase)]);
      }
    }
    return [geo.simplify(pts, 0.25)];
  }

  // Spirale: eine einzige Linie von innen nach außen, die in dunklen Bereichen wellt
  function spiral(gp, o) {
    const { w, h } = gp;
    const R = Math.hypot(w, h) / 2, rings = Math.max(5, Math.round(o.lines / 2));
    const sp = R / rings, amp = sp * 0.5 * (o.amp || 1);
    const pts = [];
    let th = 0, phase = 0;
    while (true) {
      const r = sp * th / (2 * Math.PI);
      if (r > R) break;
      const x = w / 2 + r * Math.cos(th), y = h / 2 + r * Math.sin(th);
      const inside = x >= 0 && y >= 0 && x < w && y < h;
      const d = inside ? darkness(gp, x, y, sp * 0.35) : 0;
      const dd = d < 0.06 ? 0 : d;
      phase += 0.4 * 2 * Math.PI / (sp * (1.4 - 0.9 * dd));
      const rr = r + amp * dd * Math.sin(phase);
      pts.push([w / 2 + rr * Math.cos(th), h / 2 + rr * Math.sin(th)]);
      th += 0.4 / Math.max(r, 2);
    }
    return geo.clipRect([pts], { x0: 0, y0: 0, x1: w, y1: h }).map(p => geo.simplify(p, 0.25));
  }

  const IMAGE_MODES = {
    mix: 'Konturen + Schraffur',
    contour: 'Nur Konturen',
    hatch: 'Schraffur',
    squiggle: 'Wellenlinien (eine Linie)',
    spiral: 'Spirale (eine Linie)'
  };

  // Erzeugt die Linien für ein Bild je nach Stil
  function renderImage(gray, src) {
    const o = Object.assign({ mode: 'hatch', lines: 90, levels: 3, contrast: 1, gamma: 1, detail: 0.5, smooth: 1.5, amp: 1 }, src);
    const gp = prepGray(gray, o);
    const minLen = Math.max(4, Math.max(gray.w, gray.h) / 60);
    if (o.mode === 'contour') return traceEdges(canny(gp, o.smooth, o.detail), gp.w, gp.h, minLen);
    if (o.mode === 'mix') return traceEdges(canny(gp, o.smooth, o.detail), gp.w, gp.h, minLen)
      .concat(hatchImage(gp, { lines: o.lines, levels: o.levels, thrScale: 0.85 }));
    if (o.mode === 'squiggle' || o.mode === 'spiral') {
      const lines = o.mode === 'squiggle' ? squiggle(gp, o) : spiral(gp, o);
      if (!o.mask) return lines;
      // Linien, die durch weiße Flächen laufen, nur innerhalb der ovalen Maske behalten
      const oval = [];
      for (let k = 0; k < 120; k++) {
        const t = 2 * Math.PI * k / 120;
        oval.push([gp.w / 2 + gp.w * 0.46 * Math.cos(t), gp.h / 2 + gp.h * 0.49 * Math.sin(t)]);
      }
      return geo.clipToPolygon(lines, oval);
    }
    return hatchImage(gp, o);
  }

  /* ---------------------------------------------------------------- Muster */

  const PATTERNS = {
    totoro: { label: 'Beispiel: Totoro mit Landschaft', param: '—', def: 0, min: 0, max: 0 },
    totoroSimple: { label: 'Beispiel: Totoro mit Schirm (wenige Striche)', param: '—', def: 0, min: 0, max: 0 },
    relaxo: { label: 'Beispiel: Relaxo schläft (wenige Striche)', param: '—', def: 0, min: 0, max: 0 },
    spirale: { label: 'Spirale', param: 'Windungen', def: 24, min: 3, max: 80 },
    rose: { label: 'Rosenkurve', param: 'Blätter', def: 7, min: 2, max: 19 },
    lissajous: { label: 'Lissajous', param: 'Frequenz', def: 5, min: 2, max: 15 },
    wellen: { label: 'Wellenfeld', param: 'Linien', def: 40, min: 5, max: 120 },
    kreise: { label: 'Konzentrische Kreise', param: 'Kreise', def: 20, min: 2, max: 80 },
    kalibrierung: { label: 'Kalibrierung (100 mm Quadrat)', param: '—', def: 0, min: 0, max: 0 }
  };

  function circle(cx, cy, r, n) {
    const p = [];
    n = n || Math.max(24, Math.ceil(r * 2));
    for (let k = 0; k <= n; k++) p.push([cx + r * Math.cos(2 * Math.PI * k / n), cy + r * Math.sin(2 * Math.PI * k / n)]);
    return p;
  }

  function makePattern(name, n, stepsPerMm) {
    const out = [];
    if (name === 'totoro' || name === 'totoroSimple' || name === 'relaxo') {
      return PL.examples[name]();
    } else if (name === 'spirale') {
      const p = [], N = n * 120;
      for (let k = 0; k <= N; k++) { const t = k / N, a = t * n * 2 * Math.PI, r = 500 * t; p.push([r * Math.cos(a), r * Math.sin(a)]); }
      out.push(p);
    } else if (name === 'rose') {
      const p = [], N = 3000, kk = n % 2 ? n : n / 2, per = n % 2 ? Math.PI : 2 * Math.PI;
      for (let k = 0; k <= N; k++) { const a = per * k / N, r = 500 * Math.cos(kk * a); p.push([r * Math.cos(a), r * Math.sin(a)]); }
      out.push(p);
    } else if (name === 'lissajous') {
      const p = [], N = 4000;
      for (let k = 0; k <= N; k++) { const t = 2 * Math.PI * k / N; p.push([700 * Math.sin(n * t + Math.PI / 2), 450 * Math.sin((n - 1) * t)]); }
      out.push(p);
    } else if (name === 'wellen') {
      for (let j = 0; j < n; j++) {
        const p = [];
        for (let k = 0; k <= 300; k++) {
          const x = k / 300 * 1400;
          const env = Math.sin(Math.PI * k / 300);
          p.push([x, j * (900 / n) + env * 30 * Math.sin(x / 60 + j * 0.35) * Math.sin(j / n * Math.PI)]);
        }
        out.push(j % 2 ? p.reverse() : p);
      }
    } else if (name === 'kreise') {
      for (let j = 1; j <= n; j++) out.push(circle(0, 0, 500 * j / n));
    } else if (name === 'kalibrierung') {
      const s = 100 * stepsPerMm;
      out.push([[0, 0], [s, 0], [s, s], [0, s], [0, 0]]);
      out.push(circle(s / 2, s / 2, s / 4, 120));
      out.push([[s / 2, s * 0.1], [s / 2, s * 0.9]], [[s * 0.1, s / 2], [s * 0.9, s / 2]]);
      // 10-mm-Teilstriche an der Ober- und linken Kante
      for (let k = 1; k < 10; k++) {
        const t = k * 10 * stepsPerMm, len = k === 5 ? 6 * stepsPerMm : 3 * stepsPerMm;
        out.push([[t, 0], [t, len]], [[0, t], [len, t]]);
      }
    }
    return out;
  }

  return { flattenPath, parseSVG, parseHLR, parseJSON, textToPolys, loadImageGray, hatchImage, renderImage, IMAGE_MODES, PATTERNS, makePattern };
})();
