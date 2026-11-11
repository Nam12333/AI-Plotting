// Eingebaute Beispielzeichnungen, erzeugt als Linien mit Verdeckung (hinten → vorne).
var PL = window.PL || (window.PL = {});

PL.examples = (function () {
  const geo = PL.geo;

  // Deterministischer Zufall, damit das Beispiel immer gleich aussieht
  function rng(seed) {
    return function () {
      seed |= 0; seed = seed + 0x6D2B79F5 | 0;
      let t = Math.imul(seed ^ seed >>> 15, 1 | seed);
      t = t + Math.imul(t ^ t >>> 7, 61 | t) ^ t;
      return ((t ^ t >>> 14) >>> 0) / 4294967296;
    };
  }

  function ellipse(cx, cy, rx, ry, rot, n) {
    const r = (rot || 0) * Math.PI / 180, c = Math.cos(r), s = Math.sin(r), pts = [];
    n = n || 72;
    for (let k = 0; k < n; k++) {
      const t = 2 * Math.PI * k / n, x = rx * Math.cos(t), y = ry * Math.sin(t);
      pts.push([cx + x * c - y * s, cy + x * s + y * c]);
    }
    return pts;
  }
  function polar(cx, cy, n, fr) {
    const pts = [];
    for (let k = 0; k < n; k++) { const t = 2 * Math.PI * k / n, [rx, ry] = fr(t); pts.push([cx + rx * Math.cos(t), cy + ry * Math.sin(t)]); }
    return pts;
  }
  function quad(a, b, c, n) {
    const pts = [];
    n = n || 24;
    for (let k = 0; k <= n; k++) {
      const t = k / n, u = 1 - t;
      pts.push([u * u * a[0] + 2 * u * t * b[0] + t * t * c[0], u * u * a[1] + 2 * u * t * b[1] + t * t * c[1]]);
    }
    return pts;
  }
  // Parallele Schraffurlinien, zugeschnitten auf ein Polygon
  function hatch(poly, angle, spacing, phase) {
    const b = geo.bbox([poly]), cx = b.x + b.w / 2, cy = b.y + b.h / 2, R = Math.hypot(b.w, b.h) / 2 + spacing;
    const a = angle * Math.PI / 180, dx = Math.cos(a), dy = Math.sin(a), nx = -dy, ny = dx;
    const lines = [];
    let row = 0;
    for (let t = -R + (phase || 0); t <= R; t += spacing, row++) {
      const p0 = [cx + nx * t - dx * R, cy + ny * t - dy * R], p1 = [cx + nx * t + dx * R, cy + ny * t + dy * R];
      lines.push(row % 2 ? [p1, p0] : [p0, p1]);
    }
    return geo.clipToPolygon(lines, poly);
  }

  function totoro() {
    const rnd = rng(7);
    const W = 1500, H = 950;
    const shapes = [];
    const fill = (pts, stroked) => shapes.push({ pts, closed: true, filled: true, stroked: stroked !== false });
    const line = pts => shapes.push({ pts, closed: false, filled: false });
    const lines = arr => arr.forEach(line);

    // --- Himmel: Sterne
    for (let k = 0; k < 28; k++) {
      const x = 40 + rnd() * (W - 80), y = 30 + rnd() * 300, s = 4 + rnd() * 6;
      if (Math.hypot(x - 1220, y - 150) < 90) continue;
      line([[x - s, y], [x + s, y]]); line([[x, y - s], [x, y + s]]);
    }

    // --- Mondsichel
    const moon = ellipse(1220, 150, 58, 58, 0, 90);
    fill(moon);
    const bite = ellipse(1248, 132, 50, 50, 0, 90);
    fill(bite, false);
    lines(geo.clipToPolygon([bite.concat([bite[0]])], moon));

    // --- Wolken
    function cloud(cx, cy, w, h) {
      const top = [], n = 60;
      for (let k = 0; k <= n; k++) {
        const x = -1 + 2 * k / n;
        const bump = 0.72 + 0.28 * Math.abs(Math.cos(3.2 * Math.PI * x));
        top.push([cx + x * w / 2, cy - h * Math.sqrt(Math.max(0, 1 - x * x)) * bump]);
      }
      const bottom = quad([cx + w / 2, cy], [cx, cy + h * 0.18], [cx - w / 2, cy], 16).slice(1, -1);
      fill(top.concat(bottom));
      line(quad([cx - w * 0.35, cy + h * 0.32], [cx, cy + h * 0.42], [cx + w * 0.25, cy + h * 0.3], 16));
    }
    cloud(620, 150, 300, 70);
    cloud(950, 260, 220, 50);
    cloud(180, 110, 200, 45);

    // --- Ferne Berge mit waagerechter Schraffur
    const mtn = [];
    for (let x = 0; x <= W; x += 6) {
      const y = 470 - 45 * Math.sin(x / 170 + 1) - 28 * Math.sin(x / 63 + 2) - 12 * Math.sin(x / 29) - 120 * Math.exp(-(((x - 1060) / 150) ** 2));
      mtn.push([x, y]);
    }
    mtn.push([W, H], [0, H]);
    fill(mtn);
    lines(hatch(mtn, 0, 13));

    // --- Hügel mit Grasbüscheln
    const hillY = x => 610 - 40 * Math.sin(x / 260 + 0.5) - 18 * Math.sin(x / 110);
    const hill = [];
    for (let x = 0; x <= W; x += 6) hill.push([x, hillY(x)]);
    hill.push([W, H], [0, H]);
    fill(hill);
    for (let k = 0; k < 90; k++) {
      const x = 20 + rnd() * (W - 40), y = hillY(x) + 25 + rnd() * 260, s = 7 + rnd() * 7;
      line(quad([x - 1, y], [x - s * 0.15, y - s], [x - s * 0.9, y - s * 1.35], 8));
      line(quad([x, y], [x + s * 0.1, y - s * 1.1], [x + s * 0.15, y - s * 1.9], 8));
      line(quad([x + 1, y], [x + s * 0.3, y - s * 0.8], [x + s * 1.0, y - s * 1.15], 8));
    }

    // --- Weg zum Horizont
    const pathL = quad([500, H], [720, 770], [1060, hillY(1060) + 2], 30);
    const pathR = quad([1090, hillY(1090) + 2], [960, 760], [930, H], 30);
    fill(pathL.concat(pathR));
    for (let k = 0; k < 14; k++) {
      const t = 0.15 + rnd() * 0.8, i = Math.round(t * 30);
      const a = pathL[i], b = pathR[30 - i];
      const x = a[0] + (b[0] - a[0]) * (0.2 + rnd() * 0.6), y = a[1] + (b[1] - a[1]) * 0.5;
      const sz = 3 + t * 7;
      fill(ellipse(x, y, sz * 1.5, sz * 0.8, rnd() * 40 - 20, 16));
    }

    // --- Kampferbaum
    const trunk = [
      [190, 700], [205, 600], [215, 480], [212, 380], [252, 380], [258, 480], [272, 600], [300, 700]
    ];
    fill(trunk);
    for (let k = 0; k < 6; k++) {
      const x0 = 205 + k * 15;
      const bark = [];
      for (let y = 380; y <= 700; y += 10) bark.push([x0 + 6 * Math.sin(y / 23 + k) + (y - 380) * (k - 2.5) * 0.04, y]);
      lines(geo.clipToPolygon([bark], trunk));
    }
    // Wurzeln
    line(quad([190, 700], [170, 712], [140, 712], 10));
    line(quad([300, 700], [325, 712], [360, 710], 10));
    line(quad([240, 700], [238, 712], [228, 722], 6));
    const crown = polar(250, 290, 240, t => {
      const r = 235 * (1 + 0.075 * Math.sin(9 * t) + 0.04 * Math.sin(17 * t + 1));
      return [r, r * 0.78];
    });
    fill(crown);
    // Blätter-Bögen
    const leaves = [];
    for (let k = 0; k < 85; k++) {
      const x = 60 + rnd() * 380, y = 140 + rnd() * 320, w = 14 + rnd() * 12;
      leaves.push(quad([x - w, y], [x, y - w * 0.9], [x + w, y], 10));
    }
    lines(geo.clipToPolygon(leaves, crown));
    // Schatten unten in der Krone
    lines(geo.clipRect(hatch(crown, -35, 10), { x0: 0, y0: 360, x1: W, y1: H }));

    // --- Bushaltestelle
    fill([[1325, 470], [1335, 470], [1337, 770], [1323, 770]]);
    const sign = ellipse(1330, 440, 46, 46, 0, 80);
    fill(sign);
    line(ellipse(1330, 440, 38, 38, 0, 70).concat([[1368, 440]]));
    const txt = PL.importers.textToPolys('BUS', {});
    const tb = geo.bbox(txt), ts = 1.15;
    lines(txt.map(p => p.map(([x, y]) => [1330 + (x - tb.x - tb.w / 2) * ts, 440 + (y - tb.y - tb.h / 2) * ts])));
    line([[1300, 772], [1360, 772]]);

    // --- Totoro
    const cx = 880;
    const earL = ellipse(815, 330, 22, 72, -12, 50), earR = ellipse(945, 330, 22, 72, 12, 50);
    for (const ear of [earL, earR]) { fill(ear); lines(hatch(ear, 45, 8)); }
    const body = polar(cx, 560, 160, t => {
      const s = Math.sin(t);
      return [178 * (1 + 0.12 * s), 215];
    }).map(([x, y]) => [x, Math.min(y, 762)]);
    fill(body);
    lines(hatch(body, 45, 8.5));
    // Arme
    line(quad([732, 500], [712, 610], [760, 700], 20));
    line(quad([1028, 500], [1048, 610], [1000, 700], 20));
    for (const [x, y, d] of [[760, 700, 1], [1000, 700, -1]]) {
      for (let k = -1; k <= 1; k++) line([[x + k * 9 * d, y - 4], [x + k * 9 * d + 4 * d, y + 9]]);
    }
    // Bauch
    const belly = polar(cx, 640, 100, t => { const s = Math.sin(t); return [128, 128 * (s < 0 ? 0.82 : 1)]; });
    fill(belly);
    const chev = (x, y) => line([[x - 13, y + 7], [x, y - 6], [x + 13, y + 7]]);
    [840, 880, 920].forEach(x => chev(x, 562));
    [820, 860, 900, 940].forEach(x => chev(x, 596));
    // Augen
    for (const ex of [828, 932]) {
      fill(ellipse(ex, 432, 21, 21, 0, 40));
      const px = ex + (ex < cx ? 3 : -3);
      fill(ellipse(px, 434, 10, 10, 0, 30));
      for (const r of [7, 4.5, 2]) line(ellipse(px, 434, r, r, 0, 20).concat([[px + r, 434]]));
    }
    // Nase & Mund
    const nose = ellipse(cx, 414, 15, 6, 0, 30);
    fill(nose);
    lines(hatch(nose, 0, 2.5));
    line(quad([838, 468], [cx, 488], [922, 468], 20));
    // Schnurrhaare
    for (let k = 0; k < 3; k++) {
      line(quad([800, 448 + k * 13], [760, 440 + k * 18], [712, 432 + k * 26], 12));
      line(quad([960, 448 + k * 13], [1000, 440 + k * 18], [1048, 432 + k * 26], 12));
    }
    // Blatt auf dem Kopf
    const leafA = [856, 350], leafB = [912, 296];
    const leaf = quad(leafA, [870, 292], leafB, 16).concat(quad(leafB, [920, 346], leafA, 16).slice(1, -1));
    fill(leaf);
    line(quad(leafA, [886, 326], leafB, 12));
    line(quad([862, 344], [856, 356], [858, 364], 6));

    // --- Gras im Vordergrund
    let x = -10;
    while (x < W + 10) {
      const nearFeet = x > 700 && x < 1080;
      const h = nearFeet ? 70 + rnd() * 60 : 50 + rnd() * 150;
      const w = 10 + rnd() * 10, lean = (rnd() - 0.5) * 70;
      const base = H + 5;
      const tip = [x + w / 2 + lean, base - h];
      const left = quad([x, base], [x + lean * 0.3, base - h * 0.55], tip, 10);
      const right = quad(tip, [x + w + lean * 0.3, base - h * 0.5], [x + w, base], 10).slice(1);
      fill(left.concat(right));
      x += nearFeet ? 6 + rnd() * 6 : 10 + rnd() * 22;
    }

    // --- Zusammensetzen, auf den Rahmen zuschneiden, Rahmen zeichnen
    let polys = geo.hiddenLineRemoval(shapes);
    polys = geo.clipRect(polys, { x0: 0, y0: 0, x1: W, y1: H });
    polys.push([[0, 0], [W, 0], [W, H], [0, H], [0, 0]]);
    return polys.filter(p => p.length > 1);
  }

  // Kleiner Baukasten für die schlanken Beispiele: Formen hinten → vorne
  function scene() {
    const shapes = [];
    return {
      shapes,
      fill: (pts, stroked) => shapes.push({ pts, closed: true, filled: true, stroked: stroked !== false }),
      line: pts => shapes.push({ pts, closed: false, filled: false }),
      done: () => geo.hiddenLineRemoval(shapes).filter(p => p.length > 1)
    };
  }
  const closedLoop = pts => pts.concat([pts[0]]);
  // Kleine Kralle: spitzes Dreieck, das von einem Punkt am Rand nach außen zeigt
  function claw(x, y, nx, ny, len, w) {
    const l = Math.hypot(nx, ny) || 1, ux = nx / l, uy = ny / l;
    return [[x - uy * w, y + ux * w], [x + ux * len, y + uy * len], [x + uy * w, y - ux * w]];
  }
  function zzz(x, y, s) {
    return [[x, y], [x + s, y], [x, y + s], [x + s, y + s]];
  }

  // Totoro mit Regenschirm im Regen – nur Umrisse, wenige Striche
  function totoroSimple() {
    const rnd = rng(11), sc = scene(), { fill, line } = sc;
    const cx = 500;

    // Regen
    for (let k = 0; k < 34; k++) {
      const x = 40 + rnd() * 920, y = 20 + rnd() * 640, l = 18 + rnd() * 14;
      if (x > 450 && x < 950 && y > 200) continue;   // unter dem Schirm ist es trocken
      line([[x, y], [x - l * 0.3, y + l]]);
    }

    // Boden mit Pfützen und Gras
    const ground = [];
    for (let x = 40; x <= 960; x += 10) ground.push([x, 775 + 6 * Math.sin(x / 70)]);
    line(ground);
    for (const [px, pw] of [[200, 90], [810, 70]]) {
      line(ellipse(px, 800, pw, 12, 0, 40).concat([[px + pw, 800]]));
      line(quad([px - pw * 0.5, 800], [px, 806], [px + pw * 0.45, 800], 8));
    }
    for (const gx of [90, 140, 320, 360, 650, 700, 900]) {
      const gy = 775 + 6 * Math.sin(gx / 70);
      line(quad([gx, gy], [gx - 3, gy - 14], [gx - 12, gy - 22], 6));
      line(quad([gx + 2, gy], [gx + 3, gy - 18], [gx + 4, gy - 30], 6));
      line(quad([gx + 4, gy], [gx + 9, gy - 12], [gx + 16, gy - 20], 6));
    }

    // Regenschirm (Bespannung mit gewelltem Rand)
    const ux = 700, uy = 230, ur = 230, uh = 125, ribs = 6;
    const canopy = [];
    for (let k = 0; k <= 40; k++) { const t = Math.PI + Math.PI * k / 40; canopy.push([ux + ur * Math.cos(t), uy + uh * Math.sin(t)]); }
    const edge = [];
    for (let i = ribs; i > 0; i--) {
      const x0 = ux - ur + 2 * ur * i / ribs, x1 = ux - ur + 2 * ur * (i - 1) / ribs;
      edge.push(...quad([x0, uy], [(x0 + x1) / 2, uy - 22], [x1, uy], 8).slice(1));
    }
    fill(canopy.concat(edge.slice(0, -1)));
    for (let i = 1; i < ribs; i++) {
      const x = ux - ur + 2 * ur * i / ribs;
      line(quad([ux, uy - uh], [ux + (x - ux) * 0.55, uy - uh * 0.75], [x, uy], 10));
    }
    line([[ux, uy - uh], [ux, uy - uh - 18]]);
    line([[ux, uy], [ux + 4, 590]]);
    line(quad([ux + 4, 590], [ux + 8, 618], [ux - 16, 615], 8));

    // Ohren, Körper, Bauch
    fill(ellipse(cx - 65, 330, 22, 72, -12, 40));
    fill(ellipse(cx + 65, 330, 22, 72, 12, 40));
    fill(polar(cx, 560, 120, t => [178 * (1 + 0.12 * Math.sin(t)), 215]).map(([x, y]) => [x, Math.min(y, 762)]));
    // Linker Arm hinter dem Bauch
    line(quad([cx - 148, 500], [cx - 168, 610], [cx - 120, 700], 16));
    for (let k = -1; k <= 1; k++) line([[cx - 120 + k * 9, 696], [cx - 116 + k * 9, 709]]);
    fill(polar(cx, 640, 80, t => [128, 128 * (Math.sin(t) < 0 ? 0.82 : 1)]));
    const chev = (x, y) => line([[x - 13, y + 7], [x, y - 6], [x + 13, y + 7]]);
    [-40, 0, 40].forEach(dx => chev(cx + dx, 562));
    [-60, -20, 20, 60].forEach(dx => chev(cx + dx, 596));

    // Arme: links hängend, rechts hält den Schirm
    line(quad([cx + 140, 470], [cx + 205, 505], [ux - 6, 560], 14));
    fill(ellipse(ux + 4, 572, 22, 18, 0, 24));
    for (let k = -1; k <= 1; k++) line([[ux - 8 + k * 8, 585], [ux - 4 + k * 8, 594]]);

    // Gesicht
    for (const ex of [cx - 52, cx + 52]) {
      fill(ellipse(ex, 432, 21, 21, 0, 36));
      const px = ex + (ex < cx ? 3 : -3);
      line(closedLoop(ellipse(px, 434, 9, 9, 0, 20)));
      line(closedLoop(ellipse(px, 434, 3, 3, 0, 10)));
    }
    fill(ellipse(cx, 414, 15, 6, 0, 24));
    line(quad([cx - 40, 470], [cx, 486], [cx + 40, 470], 14));
    for (let k = 0; k < 3; k++) {
      line(quad([cx - 80, 448 + k * 13], [cx - 120, 440 + k * 18], [cx - 168, 432 + k * 26], 10));
      line(quad([cx + 80, 448 + k * 13], [cx + 120, 440 + k * 18], [cx + 150, 434 + k * 22], 10));
    }
    // Blatt auf dem Kopf
    const a = [cx - 24, 350], b = [cx + 32, 296];
    fill(quad(a, [cx - 10, 292], b, 12).concat(quad(b, [cx + 40, 346], a, 12).slice(1, -1)));
    line(quad(a, [cx + 6, 326], b, 10));

    // Füße
    for (const fx of [cx - 70, cx + 70]) for (let k = -1; k <= 1; k++) line([[fx + k * 10, 752], [fx + k * 10 + 2, 764]]);
    return sc.done();
  }

  // Relaxo (Snorlax), schlafend im Sitzen
  function relaxo() {
    const rnd = rng(5), sc = scene(), { fill, line } = sc;
    const cx = 500;

    // Boden und ein paar Grashalme
    line([[60, 872], [940, 872]]);
    for (const gx of [100, 160, 840, 900]) {
      line(quad([gx, 872], [gx - 3, 856], [gx - 12, 846], 6));
      line(quad([gx + 3, 872], [gx + 4, 852], [gx + 6, 838], 6));
      line(quad([gx + 6, 872], [gx + 11, 858], [gx + 19, 850], 6));
    }

    // Ohren hinter dem Kopf
    fill([[335, 225], [352, 98], [425, 165]]);
    fill([[665, 225], [648, 98], [575, 165]]);

    // Kopf und Körper als gemeinsame Silhouette
    const body = polar(cx, 570, 140, t => [335 * (1 + 0.08 * Math.sin(t)), 300]).map(([x, y]) => [x, Math.min(y, 845)]);
    const head = ellipse(cx, 280, 215, 168, 0, 100);
    fill(body, false);
    fill(head, false);
    geo.subtractPolygon([closedLoop(body)], head).forEach(line);
    geo.subtractPolygon([closedLoop(head)], body).forEach(line);

    // Helles Gesicht mit der dunklen Spitze auf der Stirn
    const face = [].concat(
      quad([300, 330], [330, 230], [415, 222], 12),
      quad([415, 222], [470, 228], [cx, 270], 8).slice(1),
      quad([cx, 270], [530, 228], [585, 222], 8).slice(1),
      quad([585, 222], [670, 230], [700, 330], 12).slice(1),
      quad([700, 330], [690, 452], [cx, 455], 14).slice(1),
      quad([cx, 455], [310, 452], [300, 330], 14).slice(1, -1)
    );
    fill(face);
    // Geschlossene Augen, Mund mit zwei Zähnchen
    line(quad([395, 305], [428, 322], [460, 305], 10));
    line(quad([540, 305], [572, 322], [605, 305], 10));
    line(quad([395, 300], [384, 296], [380, 288], 4));
    line(quad([605, 300], [616, 296], [620, 288], 4));
    const mouth = quad([425, 370], [cx, 412], [575, 370], 24);
    line(mouth);
    for (const i of [8, 16]) {
      const [mx, my] = mouth[i];
      fill([[mx - 11, my + 1], [mx, my - 20], [mx + 11, my + 1]]);
    }
    // Wangen
    line(quad([340, 360], [350, 380], [372, 388], 8));
    line(quad([660, 360], [650, 380], [628, 388], 8));

    // Bauch
    fill(ellipse(cx, 655, 240, 185, 0, 100));

    // Arme mit Krallen
    for (const side of [-1, 1]) {
      const ax = cx + side * 262, ay = 530, rot = side * 24, rx = 72, ry = 140;
      fill(ellipse(ax, ay, rx, ry, rot, 60));
      const r = rot * Math.PI / 180, c = Math.cos(r), s = Math.sin(r);
      for (const dt of [-0.42, 0, 0.42]) {
        const t = Math.PI / 2 + dt * side * -1;
        const ex = rx * Math.cos(t), ey = ry * Math.sin(t);
        const px = ax + ex * c - ey * s, py = ay + ex * s + ey * c;
        const nx = (ex / (rx * rx)) * c - (ey / (ry * ry)) * s, ny = (ex / (rx * rx)) * s + (ey / (ry * ry)) * c;
        fill(claw(px, py, nx, ny, 26, 9));
      }
    }

    // Füße mit Ballen und Krallen
    for (const fx of [cx - 175, cx + 175]) {
      fill(ellipse(fx, 800, 118, 86, 0, 70));
      fill(ellipse(fx, 818, 62, 44, 0, 40));
      for (const t of [-Math.PI / 2 - 0.55, -Math.PI / 2, -Math.PI / 2 + 0.55]) {
        const ex = 118 * Math.cos(t), ey = 86 * Math.sin(t);
        fill(claw(fx + ex, 800 + ey, ex / (118 * 118), ey / (86 * 86), 28, 11));
      }
    }

    // Schnarch-Zzz
    line(zzz(770, 150, 34));
    line(zzz(830, 95, 46));
    line(zzz(895, 30, 58));
    void rnd;
    return sc.done();
  }

  return { totoro, totoroSimple, relaxo };
})();
