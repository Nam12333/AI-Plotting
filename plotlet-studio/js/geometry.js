// Geometrie-Hilfsfunktionen: Polylinien sind Arrays von [x,y]-Punkten.
var PL = window.PL || (window.PL = {});

PL.geo = (function () {

  function bbox(polys) {
    let x0 = Infinity, y0 = Infinity, x1 = -Infinity, y1 = -Infinity;
    for (const p of polys) for (const [x, y] of p) {
      if (x < x0) x0 = x; if (x > x1) x1 = x;
      if (y < y0) y0 = y; if (y > y1) y1 = y;
    }
    if (x0 === Infinity) return { x: 0, y: 0, w: 0, h: 0, empty: true };
    return { x: x0, y: y0, w: x1 - x0, h: y1 - y0 };
  }

  function polyLength(p) {
    let s = 0;
    for (let i = 1; i < p.length; i++) s += Math.hypot(p[i][0] - p[i - 1][0], p[i][1] - p[i - 1][1]);
    return s;
  }

  // Ramer-Douglas-Peucker, iterativ (keine Rekursionstiefe-Probleme bei langen Linien)
  function simplify(p, eps) {
    if (p.length <= 2 || eps <= 0) return p;
    const keep = new Uint8Array(p.length);
    keep[0] = keep[p.length - 1] = 1;
    const stack = [[0, p.length - 1]];
    const e2 = eps * eps;
    while (stack.length) {
      const [a, b] = stack.pop();
      const [ax, ay] = p[a], [bx, by] = p[b];
      const dx = bx - ax, dy = by - ay, l2 = dx * dx + dy * dy;
      let dmax = -1, imax = -1;
      for (let i = a + 1; i < b; i++) {
        const [px, py] = p[i];
        let t = l2 ? ((px - ax) * dx + (py - ay) * dy) / l2 : 0;
        t = t < 0 ? 0 : t > 1 ? 1 : t;
        const qx = ax + t * dx - px, qy = ay + t * dy - py;
        const d = qx * qx + qy * qy;
        if (d > dmax) { dmax = d; imax = i; }
      }
      if (dmax > e2) { keep[imax] = 1; stack.push([a, imax], [imax, b]); }
    }
    const out = [];
    for (let i = 0; i < p.length; i++) if (keep[i]) out.push(p[i]);
    return out;
  }

  // Entfernt doppelte aufeinanderfolgende Punkte
  function dedupe(p, tol) {
    if (!p.length) return p;
    const out = [p[0]];
    for (let i = 1; i < p.length; i++) {
      const q = out[out.length - 1];
      if (Math.abs(p[i][0] - q[0]) > tol || Math.abs(p[i][1] - q[1]) > tol) out.push(p[i]);
    }
    return out;
  }

  // Liang-Barsky Clipping eines Segments gegen ein Rechteck
  function clipSeg(ax, ay, bx, by, r) {
    let t0 = 0, t1 = 1;
    const dx = bx - ax, dy = by - ay;
    const P = [-dx, dx, -dy, dy], Q = [ax - r.x0, r.x1 - ax, ay - r.y0, r.y1 - ay];
    for (let i = 0; i < 4; i++) {
      if (P[i] === 0) { if (Q[i] < 0) return null; }
      else {
        const t = Q[i] / P[i];
        if (P[i] < 0) { if (t > t1) return null; if (t > t0) t0 = t; }
        else { if (t < t0) return null; if (t < t1) t1 = t; }
      }
    }
    return [ax + t0 * dx, ay + t0 * dy, ax + t1 * dx, ay + t1 * dy, t0, t1];
  }

  // Schneidet Polylinien auf ein Rechteck {x0,y0,x1,y1} zu
  function clipRect(polys, r) {
    const out = [];
    for (const p of polys) {
      let cur = null;
      if (p.length === 1) {
        const [x, y] = p[0];
        if (x >= r.x0 && x <= r.x1 && y >= r.y0 && y <= r.y1) out.push(p);
        continue;
      }
      for (let i = 1; i < p.length; i++) {
        const c = clipSeg(p[i - 1][0], p[i - 1][1], p[i][0], p[i][1], r);
        if (!c) { if (cur) { out.push(cur); cur = null; } continue; }
        if (!cur) cur = [[c[0], c[1]]];
        cur.push([c[2], c[3]]);
        if (c[5] < 1) { out.push(cur); cur = null; }
      }
      if (cur) out.push(cur);
    }
    return out;
  }

  function pointInPoly(x, y, poly) {
    let inside = false;
    for (let i = 0, j = poly.length - 1; i < poly.length; j = i++) {
      const [xi, yi] = poly[i], [xj, yj] = poly[j];
      if ((yi > y) !== (yj > y) && x < (xj - xi) * (y - yi) / (yj - yi) + xi) inside = !inside;
    }
    return inside;
  }

  // Entfernt die Teile der Polylinien, die innerhalb des Polygons liegen (Verdeckung).
  // Mit keepInside = true bleiben umgekehrt nur die Teile innerhalb übrig.
  function subtractPolygon(polys, poly, keepInside) {
    const pb = bbox([poly]);
    const out = [];
    const n = poly.length;
    for (const p of polys) {
      const b = bbox([p]);
      if (b.x > pb.x + pb.w || b.x + b.w < pb.x || b.y > pb.y + pb.h || b.y + b.h < pb.y) { if (!keepInside) out.push(p); continue; }
      let cur = null;
      const flush = () => { if (cur && cur.length > 1) out.push(cur); cur = null; };
      for (let i = 1; i < p.length; i++) {
        const [ax, ay] = p[i - 1], [bx, by] = p[i];
        const ts = [0, 1];
        const dx = bx - ax, dy = by - ay;
        for (let k = 0; k < n; k++) {
          const [cx, cy] = poly[k], [ex, ey] = poly[(k + 1) % n];
          const fx = ex - cx, fy = ey - cy;
          const den = dx * fy - dy * fx;
          if (Math.abs(den) < 1e-12) continue;
          const t = ((cx - ax) * fy - (cy - ay) * fx) / den;
          const u = ((cx - ax) * dy - (cy - ay) * dx) / den;
          if (t > 0 && t < 1 && u >= 0 && u <= 1) ts.push(t);
        }
        ts.sort((a, b) => a - b);
        for (let k = 1; k < ts.length; k++) {
          const ta = ts[k - 1], tb = ts[k];
          if (tb - ta < 1e-9) continue;
          const tm = (ta + tb) / 2;
          const visible = pointInPoly(ax + dx * tm, ay + dy * tm, poly) === !!keepInside;
          if (visible) {
            const s = [ax + dx * ta, ay + dy * ta];
            if (!cur) cur = [s];
            cur.push([ax + dx * tb, ay + dy * tb]);
          } else flush();
        }
      }
      flush();
    }
    return out;
  }

  // Wendet Verdeckung an: Liste von {pts, closed, filled}; gefüllte geschlossene Formen verdecken frühere Linien
  function hiddenLineRemoval(shapes) {
    let acc = [];
    for (const s of shapes) {
      if (s.filled && s.closed && s.pts.length >= 3) acc = subtractPolygon(acc, s.pts);
      if (s.stroked !== false) acc.push(s.closed ? s.pts.concat([s.pts[0]]) : s.pts);
    }
    return acc;
  }

  // Reihenfolge-Optimierung: gieriger Nächster-Nachbar mit Raster-Index, Linien dürfen umgedreht werden.
  function optimizeOrder(polys, start) {
    const n = polys.length;
    if (n <= 1) return polys.slice();
    const b = bbox(polys);
    const cell = Math.max(1, Math.sqrt((b.w * b.h + 1) / n) * 1.5);
    const gw = Math.max(1, Math.ceil((b.w + 1) / cell)), gh = Math.max(1, Math.ceil((b.h + 1) / cell));
    const grid = new Map();
    const key = (gx, gy) => gy * gw + gx;
    const cellOf = (x, y) => [Math.min(gw - 1, Math.max(0, Math.floor((x - b.x) / cell))), Math.min(gh - 1, Math.max(0, Math.floor((y - b.y) / cell)))];
    const add = (i, end) => {
      const p = polys[i], pt = end ? p[p.length - 1] : p[0];
      const [gx, gy] = cellOf(pt[0], pt[1]);
      const k = key(gx, gy);
      if (!grid.has(k)) grid.set(k, []);
      grid.get(k).push(i * 2 + end);
    };
    for (let i = 0; i < n; i++) { add(i, 0); add(i, 1); }
    const used = new Uint8Array(n);
    const out = [];
    let [cx, cy] = start;
    for (let iter = 0; iter < n; iter++) {
      const [gx, gy] = cellOf(cx, cy);
      let best = -1, bd = Infinity;
      const maxR = Math.max(gw, gh);
      for (let r = 0; r <= maxR; r++) {
        // Ring r durchsuchen
        for (let yy = gy - r; yy <= gy + r; yy++) {
          if (yy < 0 || yy >= gh) continue;
          const edgeRow = yy === gy - r || yy === gy + r;
          for (let xx = gx - r; xx <= gx + r; xx += edgeRow ? 1 : 2 * r || 1) {
            if (xx < 0 || xx >= gw) continue;
            const lst = grid.get(key(xx, yy));
            if (!lst) continue;
            for (let k = lst.length - 1; k >= 0; k--) {
              const e = lst[k], i = e >> 1;
              if (used[i]) { lst[k] = lst[lst.length - 1]; lst.pop(); continue; }
              const p = polys[i], pt = (e & 1) ? p[p.length - 1] : p[0];
              const d = (pt[0] - cx) ** 2 + (pt[1] - cy) ** 2;
              if (d < bd) { bd = d; best = e; }
            }
          }
        }
        // Abbruch, wenn der nächste Ring garantiert weiter weg ist
        if (best >= 0 && Math.sqrt(bd) <= r * cell) break;
      }
      if (best < 0) break;
      const i = best >> 1;
      used[i] = 1;
      const p = (best & 1) ? polys[i].slice().reverse() : polys[i];
      out.push(p);
      [cx, cy] = p[p.length - 1];
    }
    return out;
  }

  // Verbindet Linien, deren Enden fast zusammenfallen (spart Stift-Hebungen)
  function joinPolys(polys, tol, liftEnds) {
    if (!polys.length) return polys;
    const out = [polys[0].slice()];
    for (let i = 1; i < polys.length; i++) {
      const last = out[out.length - 1], e = last[last.length - 1], s = polys[i][0];
      const lift = liftEnds && (liftEnds.has(e) || liftEnds.has(s));
      if (!lift && Math.hypot(e[0] - s[0], e[1] - s[1]) <= tol) {
        for (let k = 1; k < polys[i].length; k++) last.push(polys[i][k]);
      } else out.push(polys[i].slice());
    }
    return out;
  }

  function travelLength(polys, start) {
    let [x, y] = start, s = 0;
    for (const p of polys) {
      s += Math.hypot(p[0][0] - x, p[0][1] - y);
      [x, y] = p[p.length - 1];
    }
    return s + Math.hypot(x - start[0], y - start[1]);
  }

  const clipToPolygon = (polys, poly) => subtractPolygon(polys, poly, true);

  return { bbox, polyLength, simplify, dedupe, clipRect, subtractPolygon, clipToPolygon, hiddenLineRemoval, pointInPoly, optimizeOrder, joinPolys, travelLength };
})();
