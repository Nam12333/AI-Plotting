"""Plotzeit-Schätzung (ki/plotplan.py) gegen die Web-App.

Aufruf (aus plotlet-studio):  ki\\.venv\\Scripts\\python -m unittest discover -s ki/tests -v"""
import json
import shutil
import subprocess
import sys
import unittest
from pathlib import Path

import numpy as np

KI = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(KI))
import plotplan  # noqa: E402

JS = KI.parent / "js"

# planObjects aus js/app.js für ein Porträt-Objekt (cardObjects + Stiftheben), mit den echten Modulen
# js/geometry.js und js/toolpath.js. Eingabe: {polys, W, H, S, penLift}, Ausgabe: stats.
HARNESS = r"""
global.window = global;
require(process.argv[1] + '/geometry.js');
require(process.argv[1] + '/toolpath.js');
const geo = PL.geo, tp = PL.toolpath;
const inp = JSON.parse(require('fs').readFileSync(0, 'utf8'));
const S = inp.S;
const r = { x0: -S.workW / 2 + S.margin, x1: S.workW / 2 - S.margin, y0: S.margin, y1: S.workH - S.margin };
const scale = Math.min((r.x1 - r.x0) / inp.W, (r.y1 - r.y0) / inp.H);
const cx = (r.x0 + r.x1) / 2, cy = (r.y0 + r.y1) / 2;
const xf = ([x, y]) => [cx + scale * (x - inp.W / 2), cy + scale * (y - inp.H / 2)];
let polys = [];
const liftEnds = new WeakSet();
for (const pl of inp.polys.filter(p => p.length > 1)) {
  let paths = [geo.dedupe(pl.map(xf), 0.25)];
  if (S.clipToArea) paths = geo.clipRect(paths, r);
  for (let p of paths) {
    if (S.simplify > 0) p = geo.simplify(p, S.simplify);
    if (inp.penLift) { liftEnds.add(p[0]); liftEnds.add(p[p.length - 1]); }
    polys.push(p);
  }
}
if (S.optimize) polys = geo.optimizeOrder(polys, [0, 0]);
polys = geo.joinPolys(polys, S.joinTol, liftEnds);
const st = tp.stats(tp.build(polys, S, liftEnds));
st.polys = polys.length;
console.log(JSON.stringify(st));
"""


def random_strokes(rng, n, W, H):
    out = []
    for _ in range(n):
        k = int(rng.integers(2, 25))
        start = rng.uniform([0, 0], [W, H])
        steps = rng.normal(0, 3, (k - 1, 2)).cumsum(0)
        out.append(np.vstack([start, start + steps]).round(2))
    return out


class PlotPlanTest(unittest.TestCase):
    def test_single_stroke_by_hand(self):
        # Ein waagerechter Strich über 100 Schritte: Stift hoch, hinfahren, ab, zeichnen, hoch, zurück
        s = plotplan.settings({"optimize": False, "simplify": 0, "returnHome": True})
        st = plotplan.build_stats([[(10.0, 20.0), (110.0, 20.0)]], s)
        self.assertEqual(st["lifts"], 1)
        self.assertAlmostEqual(st["draw"], 100.0)
        z = s["zDelay"] + s["cmdOverhead"]
        move = lambda steps: steps * s["msPerStep"] + s["cmdOverhead"]
        # Start-Z, hinfahren (max(10, 20) Schritte), Z ab, zeichnen, Z hoch, Rückfahrt (max(110, 20))
        self.assertAlmostEqual(st["ms"], z + move(20) + z + move(100) + z + move(110))

    def test_pen_lift_never_joins(self):
        # Mit Stiftheben werden auch fast berührende Striche nicht verbunden (Lücke 0,2 px = 1,6 Schritte < joinTol)
        a, b = [(0, 0), (50, 0)], [(50.2, 0), (100, 0)]
        lifted = plotplan.plan([a, b], 200, 100, {"margin": 0}, pen_lift=True)
        joined = plotplan.plan([a, b], 200, 100, {"margin": 0}, pen_lift=False)
        self.assertEqual(lifted["lifts"], 2)
        self.assertEqual(joined["lifts"], 1)
        self.assertGreater(lifted["ms"], joined["ms"])

    def test_stroke_ms_counts_pen_moves(self):
        s = plotplan.settings()
        q = np.array([[0, 0], [10, 0]])
        self.assertAlmostEqual(plotplan.stroke_ms(q, 1.0, s), 10 * s["msPerStep"] + s["cmdOverhead"] + 2 * (s["zDelay"] + s["cmdOverhead"]))

    @unittest.skipUnless(shutil.which("node"), "Node.js nicht gefunden")
    def test_matches_web_app(self):
        rng = np.random.default_rng(3)
        W, H = 614, 768
        for case, (pen_lift, over) in enumerate([(True, {}), (False, {}), (True, {"yScale": 0.66, "simultaneous": False})]):
            strokes = random_strokes(rng, 40, W, H)
            s = plotplan.settings(over)
            inp = {"polys": [q.tolist() for q in strokes], "W": W, "H": H, "S": s, "penLift": pen_lift}
            out = subprocess.run(["node", "-e", HARNESS, str(JS)], input=json.dumps(inp), capture_output=True, text=True, check=True)
            js = json.loads(out.stdout)
            py = plotplan.plan(strokes, W, H, over, pen_lift=pen_lift)
            with self.subTest(case=case):
                self.assertEqual(py["lifts"], js["lifts"])
                self.assertEqual(py["count"], js["count"])
                self.assertAlmostEqual(py["ms"], js["ms"], delta=1e-6 * js["ms"])
                self.assertAlmostEqual(py["draw"], js["draw"], delta=1e-6 * js["draw"])
                self.assertAlmostEqual(py["travel"], js["travel"], delta=1e-6 * max(js["travel"], 1))


if __name__ == "__main__":
    unittest.main()
