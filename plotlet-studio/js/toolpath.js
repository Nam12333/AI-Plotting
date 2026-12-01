// Erzeugt die Plotter-Befehle (l<dx>,<dy> / Z<winkel>) und schätzt die Laufzeit.
var PL = window.PL || (window.PL = {});

PL.toolpath = (function () {

  // Wandelt eine relative Papier-Bewegung in Maschinen-Schritte um
  function machineDelta(dx, dy, m) {
    return [Math.round(dx * (m.invertX ? -1 : 1)), Math.round(dy * (m.invertY ? -1 : 1) * m.yScale)];
  }

  function cmdText(c) { return c.t === 'l' ? `l${c.mx},${c.my}` : `Z${c.a}`; }

  // Schätzt die Dauer eines Befehls in ms
  function cmdTime(c, m) {
    if (c.t === 'Z') return m.zDelay + m.cmdOverhead;
    const steps = m.simultaneous ? Math.max(Math.abs(c.mx), Math.abs(c.my)) : Math.abs(c.mx) + Math.abs(c.my);
    return steps * m.msPerStep + m.cmdOverhead;
  }

  // polys: Polylinien in Papier-Schritten, Ursprung (0,0) = Startposition des Stifts.
  function build(polys, m, liftEnds) {
    const cmds = [];
    let x = 0, y = 0, pen = 'up';
    const maxSeg = Math.max(50, m.maxSegment || 500);
    const push = c => { c.text = cmdText(c); c.ms = cmdTime(c, m); cmds.push(c); };
    const z = (state) => {
      if (pen === state) return;
      pen = state;
      push({ t: 'Z', a: state === 'down' ? m.penDown : m.penUp, pen, x, y });
    };
    const moveTo = (tx, ty) => {
      tx = Math.round(tx); ty = Math.round(ty);
      let dx = tx - x, dy = ty - y;
      if (!dx && !dy) return;
      // Lange Bewegungen aufteilen (feinerer Fortschritt, kleinere Zahlen für die Firmware)
      const n = Math.max(1, Math.ceil((Math.abs(dx) + Math.abs(dy)) / maxSeg));
      let px = x, py = y;
      for (let k = 1; k <= n; k++) {
        const nx = x + Math.round(dx * k / n), ny = y + Math.round(dy * k / n);
        const last = cmds[cmds.length - 1];
        const sx = nx - px, sy = ny - py;
        // Kollineare Fortsetzung mit gleichem Stiftzustand zusammenfassen
        if (n === 1 && last && last.t === 'l' && last.pen === pen && last.dx * sy === last.dy * sx &&
            last.dx * sx + last.dy * sy > 0 && Math.abs(last.dx + sx) + Math.abs(last.dy + sy) <= maxSeg) {
          last.dx += sx; last.dy += sy;
          [last.mx, last.my] = machineDelta(last.dx, last.dy, m);
          last.x = nx; last.y = ny;
          last.text = cmdText(last); last.ms = cmdTime(last, m);
        } else {
          const [mx, my] = machineDelta(sx, sy, m);
          push({ t: 'l', dx: sx, dy: sy, mx, my, pen, x: nx, y: ny, fx: px, fy: py });
        }
        px = nx; py = ny;
      }
      x = tx; y = ty;
    };

    push({ t: 'Z', a: m.penUp, pen: 'up', x: 0, y: 0 });
    let lastEnd;
    for (const p of polys) {
      if (!p.length) continue;
      const sx = Math.round(p[0][0]), sy = Math.round(p[0][1]);
      const lift = liftEnds && (liftEnds.has(lastEnd) || liftEnds.has(p[0]));
      lastEnd = p[p.length - 1];
      if (!lift && pen === 'down' && Math.hypot(sx - x, sy - y) <= m.joinTol) {
        moveTo(sx, sy);
      } else {
        z('up');
        moveTo(sx, sy);
      }
      z('down');
      for (let k = 1; k < p.length; k++) moveTo(p[k][0], p[k][1]);
    }
    z('up');
    if (m.returnHome) moveTo(0, 0);
    return cmds;
  }

  // Maschinenbewegungen sind ganzzahlig; durch Rundung der Y-Skalierung kann sich ein Fehler aufsummieren.
  // Darum rechnen wir die Maschinen-Deltas aus absoluten Positionen nach.
  function fixMachineRounding(cmds, m) {
    let ax = 0, ay = 0, mxAcc = 0, myAcc = 0;
    for (const c of cmds) {
      if (c.t !== 'l') continue;
      ax += c.dx; ay += c.dy;
      const [tx, ty] = machineDelta(ax, ay, m);
      c.mx = tx - mxAcc; c.my = ty - myAcc;
      mxAcc = tx; myAcc = ty;
      c.text = cmdText(c); c.ms = cmdTime(c, m);
    }
    return cmds;
  }

  function stats(cmds) {
    let draw = 0, travel = 0, lifts = 0, ms = 0;
    for (const c of cmds) {
      ms += c.ms;
      if (c.t === 'l') {
        const d = Math.hypot(c.dx, c.dy);
        if (c.pen === 'down') draw += d; else travel += d;
      } else if (c.pen === 'down') lifts++;
    }
    return { draw, travel, lifts, ms, count: cmds.length };
  }

  // Validiert Rohbefehle wie die Firmware sie versteht
  function parseRaw(s) {
    s = s.trim();
    let m = /^l(-?\d+),(-?\d+)$/.exec(s);
    if (m) return { t: 'l', mx: +m[1], my: +m[2] };
    m = /^Z(\d{1,3})$/.exec(s);
    if (m && +m[1] <= 180) return { t: 'Z', a: +m[1] };
    return null;
  }

  return { build: (polys, m, liftEnds) => fixMachineRounding(build(polys, m, liftEnds), m), stats, cmdTime, machineDelta, parseRaw };
})();
