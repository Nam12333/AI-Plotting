"""Plotzeit wie in der Web-App schätzen (Nachbau von planObjects in js/app.js und js/toolpath.js).

Die KI-Seite braucht die Schätzung, um eine Zeichnung innerhalb einer wählbaren Plotzeit zu halten.
Rechenweg und Standardwerte entsprechen der App; ein Test vergleicht beide Umsetzungen direkt mit Node.
Einheiten: Plotter-Schritte, Zeiten in ms."""
import math

import numpy as np

# Standardwerte der Einstellungen (SCHEMA in js/app.js)
DEFAULTS = {
    "workW": 1600, "workH": 1000, "margin": 40, "stepsPerMm": 10.5,
    "penUp": 90, "penDown": 26, "zDelay": 200,
    "invertX": False, "invertY": False, "yScale": 1.0, "msPerStep": 12.5, "simultaneous": True, "maxSegment": 500,
    "optimize": True, "simplify": 0.6, "joinTol": 3, "clipToArea": True, "returnHome": True,
    "cmdOverhead": 10,
}


def settings(overrides=None):
    s = dict(DEFAULTS)
    for k, v in (overrides or {}).items():
        if k in DEFAULTS and v is not None:
            s[k] = type(DEFAULTS[k])(v)
    return s


def safe_rect(s):
    return {"x0": -s["workW"] / 2 + s["margin"], "x1": s["workW"] / 2 - s["margin"],
            "y0": s["margin"], "y1": s["workH"] - s["margin"]}


def card_transform(W, H, s, box=None):
    """Wie cardObjects: Bild (W x H Pixel) in den Bereich box (Schritte) einpassen und zentrieren.
    Liefert (Faktor Schritte je Pixel, Verschiebung)."""
    b = box or safe_rect(s)
    scale = min((b["x1"] - b["x0"]) / W, (b["y1"] - b["y0"]) / H)
    cx, cy = (b["x0"] + b["x1"]) / 2, (b["y0"] + b["y1"]) / 2
    return scale, np.array([cx - scale * W / 2, cy - scale * H / 2])


# --------------------------------------------------------------------------- Geometrie (js/geometry.js)

def _dedupe(p, tol):
    out = [p[0]]
    for q in p[1:]:
        if abs(q[0] - out[-1][0]) > tol or abs(q[1] - out[-1][1]) > tol:
            out.append(q)
    return out


def _simplify(p, eps):
    """Ramer-Douglas-Peucker wie geo.simplify."""
    n = len(p)
    if n <= 2 or eps <= 0:
        return p
    keep = [False] * n
    keep[0] = keep[-1] = True
    stack = [(0, n - 1)]
    e2 = eps * eps
    while stack:
        a, b = stack.pop()
        ax, ay = p[a]
        bx, by = p[b]
        dx, dy = bx - ax, by - ay
        l2 = dx * dx + dy * dy
        dmax, imax = -1.0, -1
        for i in range(a + 1, b):
            px, py = p[i]
            t = ((px - ax) * dx + (py - ay) * dy) / l2 if l2 else 0.0
            t = 0.0 if t < 0 else 1.0 if t > 1 else t
            qx, qy = ax + t * dx - px, ay + t * dy - py
            d = qx * qx + qy * qy
            if d > dmax:
                dmax, imax = d, i
        if dmax > e2:
            keep[imax] = True
            stack.append((a, imax))
            stack.append((imax, b))
    return [q for q, k in zip(p, keep) if k]


def _clip_seg(ax, ay, bx, by, r):
    t0, t1 = 0.0, 1.0
    dx, dy = bx - ax, by - ay
    for P, Q in ((-dx, ax - r["x0"]), (dx, r["x1"] - ax), (-dy, ay - r["y0"]), (dy, r["y1"] - ay)):
        if P == 0:
            if Q < 0:
                return None
        else:
            t = Q / P
            if P < 0:
                if t > t1:
                    return None
                t0 = max(t0, t)
            else:
                if t < t0:
                    return None
                t1 = min(t1, t)
    return ax + t0 * dx, ay + t0 * dy, ax + t1 * dx, ay + t1 * dy, t1


def _clip_rect(polys, r):
    out = []
    for p in polys:
        if len(p) == 1:
            x, y = p[0]
            if r["x0"] <= x <= r["x1"] and r["y0"] <= y <= r["y1"]:
                out.append(p)
            continue
        cur = None
        for i in range(1, len(p)):
            c = _clip_seg(p[i - 1][0], p[i - 1][1], p[i][0], p[i][1], r)
            if c is None:
                if cur:
                    out.append(cur)
                    cur = None
                continue
            if cur is None:
                cur = [(c[0], c[1])]
            cur.append((c[2], c[3]))
            if c[4] < 1:
                out.append(cur)
                cur = None
        if cur:
            out.append(cur)
    return out


def _optimize_order(polys, start):
    """Gieriger Nächster-Nachbar über beide Enden (wie geo.optimizeOrder, dort mit Rasterindex)."""
    n = len(polys)
    if n <= 1:
        return list(polys)
    ends = np.array([[p[0], p[-1]] for p in polys], np.float64).reshape(-1, 2)
    used = np.zeros(n, bool)
    out = []
    cx, cy = start
    for _ in range(n):
        d = (ends[:, 0] - cx) ** 2 + (ends[:, 1] - cy) ** 2
        d[np.repeat(used, 2)] = np.inf
        e = int(np.argmin(d))
        i = e >> 1
        used[i] = True
        p = polys[i][::-1] if e & 1 else polys[i]
        out.append(p)
        cx, cy = p[-1]
    return out


def _join_polys(polys, tol, lift_all):
    if not polys or lift_all:
        return polys
    out = [list(polys[0])]
    for p in polys[1:]:
        e, s = out[-1][-1], p[0]
        if math.hypot(e[0] - s[0], e[1] - s[1]) <= tol:
            out[-1].extend(p[1:])
        else:
            out.append(list(p))
    return out


# --------------------------------------------------------------------------- Befehle und Zeit (js/toolpath.js)

def _round(v):
    return math.floor(v + 0.5)          # wie Math.round in JavaScript


def _machine(dx, dy, s):
    return _round(dx * (-1 if s["invertX"] else 1)), _round(dy * (-1 if s["invertY"] else 1) * s["yScale"])


def _cmd_ms(c, s):
    if c[0] == "Z":
        return s["zDelay"] + s["cmdOverhead"]
    mx, my = c[3], c[4]
    steps = max(abs(mx), abs(my)) if s["simultaneous"] else abs(mx) + abs(my)
    return steps * s["msPerStep"] + s["cmdOverhead"]


def build_stats(polys, s, lift_all=True):
    """Befehle wie toolpath.build erzeugen und wie toolpath.stats zusammenzählen."""
    cmds = []          # ("l", dx, dy, mx, my, pen) oder ("Z", pen)
    x = y = 0
    pen = "up"
    max_seg = max(50, s["maxSegment"] or 500)

    def z(state):
        nonlocal pen
        if pen == state:
            return
        pen = state
        cmds.append(("Z", pen))

    def move_to(tx, ty):
        nonlocal x, y
        tx, ty = _round(tx), _round(ty)
        dx, dy = tx - x, ty - y
        if not dx and not dy:
            return
        n = max(1, math.ceil((abs(dx) + abs(dy)) / max_seg))
        px, py = x, y
        for k in range(1, n + 1):
            nx, ny = x + _round(dx * k / n), y + _round(dy * k / n)
            sx, sy = nx - px, ny - py
            last = cmds[-1] if cmds else None
            if (n == 1 and last and last[0] == "l" and last[5] == pen and last[1] * sy == last[2] * sx
                    and last[1] * sx + last[2] * sy > 0 and abs(last[1] + sx) + abs(last[2] + sy) <= max_seg):
                ndx, ndy = last[1] + sx, last[2] + sy
                cmds[-1] = ("l", ndx, ndy) + _machine(ndx, ndy, s) + (pen,)
            else:
                cmds.append(("l", sx, sy) + _machine(sx, sy, s) + (pen,))
            px, py = nx, ny
        x, y = tx, ty

    cmds.append(("Z", "up"))
    for p in polys:
        if not len(p):
            continue
        sx, sy = _round(p[0][0]), _round(p[0][1])
        if not lift_all and pen == "down" and math.hypot(sx - x, sy - y) <= s["joinTol"]:
            move_to(sx, sy)
        else:
            z("up")
            move_to(sx, sy)
        z("down")
        for q in p[1:]:
            move_to(q[0], q[1])
    z("up")
    if s["returnHome"]:
        move_to(0, 0)
    # fixMachineRounding: Maschinen-Deltas aus absoluten Positionen nachrechnen
    if s["yScale"] != 1 or s["invertX"] or s["invertY"]:
        ax = ay = mxa = mya = 0
        for i, c in enumerate(cmds):
            if c[0] != "l":
                continue
            ax += c[1]
            ay += c[2]
            tx, ty = _machine(ax, ay, s)
            cmds[i] = c[:3] + (tx - mxa, ty - mya, c[5])
            mxa, mya = tx, ty
    draw = travel = 0.0
    lifts = 0
    ms = 0.0
    for c in cmds:
        ms += _cmd_ms(c, s)
        if c[0] == "l":
            d = math.hypot(c[1], c[2])
            if c[5] == "down":
                draw += d
            else:
                travel += d
        elif c[1] == "down":
            lifts += 1
    return {"draw": draw, "travel": travel, "lifts": lifts, "ms": ms, "count": len(cmds)}


def plan(polys_px, W, H, plotter=None, pen_lift=True, box=None):
    """Plotzeit und Wege einer Porträt-Variante auf der Karte (wie app.estimateCard).
    polys_px: Polylinien in Pixeln des Porträts (W x H). box: Porträtbereich in Schritten (Standard: plotter["box"]
    bzw. der ganze sichere Bereich). Ergebnis in Schritten bzw. ms, dazu mm und min."""
    s = settings(plotter)
    box = box or (plotter or {}).get("box")
    scale, off = card_transform(W, H, s, box)
    polys = []
    for p in polys_px:
        a = np.asarray(p, np.float64)
        if len(a) < 2:                                       # cardObjects lässt Einzelpunkte weg
            continue
        paths = [_dedupe([tuple(q) for q in a * scale + off], 0.25)]
        if s["clipToArea"]:
            paths = _clip_rect(paths, safe_rect(s))
        for q in paths:
            polys.append(_simplify(q, s["simplify"]) if s["simplify"] > 0 else q)
    if s["optimize"]:
        polys = _optimize_order(polys, (0.0, 0.0))
    polys = _join_polys(polys, s["joinTol"], pen_lift)
    st = build_stats(polys, s, lift_all=pen_lift)
    st["polys"] = len(polys)
    st["draw_mm"] = st["draw"] / s["stepsPerMm"]
    st["travel_mm"] = st["travel"] / s["stepsPerMm"]
    st["minutes"] = st["ms"] / 60000
    return st


def stroke_ms(p_px, scale, s):
    """Schnelle Näherung für die Zeit eines einzelnen Strichs (Zeichnen + Stift ab/auf, ohne Leerfahrt).
    Wird in der Verbesserungsschleife pro Änderung gebraucht; der Rest wird gegen plan() abgeglichen."""
    a = np.asarray(p_px, np.float64) * scale
    if len(a) < 2:
        return 0.0
    d = np.abs(np.diff(a, axis=0))
    steps = d.max(1) if s["simultaneous"] else d.sum(1)
    segs = max(1, int(np.count_nonzero(steps > 0.5)))
    return float(steps.sum()) * s["msPerStep"] + segs * s["cmdOverhead"] + 2 * (s["zDelay"] + s["cmdOverhead"])
