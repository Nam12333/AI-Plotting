"""Verbesserungsschleife (ki/refine.py): Bewertung, lokale Änderungen, Zeitbudget, beste Variante.

Läuft ohne KI-Modelle auf einer kleinen künstlichen Vorlage.
Aufruf (aus plotlet-studio):  ki\\.venv\\Scripts\\python -m unittest discover -s ki/tests -v"""
import inspect
import sys
import unittest
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import oneline  # noqa: E402
import plotplan  # noqa: E402
import refine  # noqa: E402
import vision  # noqa: E402

H, W, PEN = 160, 128, 4.0


def make_target(dark_box=(40, 80, 30, 90), eye_box=(20, 36, 40, 70)):
    """Hell mit einem dunklen Feld (Schatten) und einem „Auge“ mit hohem Gewicht."""
    tone = np.zeros((H, W), np.float32)
    y0, y1, x0, x1 = dark_box
    tone[y0:y1, x0:x1] = 0.5
    eye = np.zeros((H, W), bool)
    a, b, c, d = eye_box
    eye[a:b, c:d] = True
    w = np.ones((H, W), np.float32)
    w[eye] = refine.EYE_W
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
    return {"T": tone.copy(), "tone": tone, "w": w, "feat": eye, "eye": eye, "hatch_ok": ~eye, "pen": PEN,
            "gray": (255 - tone * 400).clip(0, 255).astype(np.uint8), "tone_scale": 1.0,
            "field": (np.full((H, W), 0.7071, np.float32), np.full((H, W), -0.7071, np.float32))}


def hline(y, x0, x1, n=12):
    return np.stack([np.linspace(x0, x1, n), np.full(n, float(y))], 1)


def draft():
    """Kontur, zwei sich fast berührende Schraffurlinien (verschmelzen) und eine Schraffur im Hellen."""
    strokes = [np.array([[10, 10], [118, 10], [118, 150], [10, 150], [10, 10.5]], float),   # Rahmen (Kontur)
               hline(50, 35, 85), hline(52.5, 35, 85),                                       # verschmelzen
               hline(120, 20, 100), hline(28, 45, 65)]                                       # hell / Auge
    kinds = ["line", "hatch", "hatch", "hatch", "fixed"]
    return strokes, kinds


def plan_fn(strokes):
    return plotplan.plan(strokes, W, H)["ms"]


class EvaluateTest(unittest.TestCase):
    def test_empty_drawing_tone_error(self):
        t = make_target()
        e = refine.evaluate([], t)
        self.assertGreater(e["tone"], 0)
        self.assertEqual(e["merge"], 0)
        self.assertEqual(e["dark"], 0)

    def test_shadow_strokes_reduce_tone_error(self):
        t = make_target()
        shadow = [hline(y, 32, 88) for y in np.arange(42, 80, PEN * 1.6)]
        self.assertLess(refine.evaluate(shadow, t)["tone"], refine.evaluate([], t)["tone"])

    def test_too_dark_is_penalised(self):
        t = make_target()
        light_area = [hline(y, 20, 100) for y in np.arange(100, 140, PEN * 0.9)]   # dicht, wo es hell sein soll
        self.assertGreater(refine.evaluate(light_area, t)["dark"], 0)

    def test_merging_strokes_are_penalised(self):
        t = make_target()
        apart = refine.evaluate([hline(100, 20, 100), hline(100 + PEN * 2, 20, 100)], t)
        merged = refine.evaluate([hline(100, 20, 100), hline(100 + PEN * 0.8, 20, 100)], t)
        self.assertEqual(apart["merge"], 0)
        self.assertGreater(merged["merge"], 0)

    def test_self_overlap_of_one_line(self):
        # Eine Haarnadel (hin und knapp daneben zurück) verschmilzt mit sich selbst
        q = np.vstack([hline(100, 20, 100), hline(101, 100, 20)])
        self.assertGreater(refine.self_overlap(q, PEN, np.ones((H, W), np.float32)), 0)
        self.assertEqual(refine.self_overlap(hline(100, 20, 100), PEN, np.ones((H, W), np.float32)), 0)

    def test_eye_region_weighs_more(self):
        # Derselbe falsche Strich im Auge kostet mit Augen-Gewicht mehr als mit Grundgewicht
        stray = [hline(28, 42, 68)]
        t = make_target()
        self.assertGreater(refine.evaluate(stray, t, t["feat"])["total"], 0)
        flat = make_target()
        flat["w"] = np.ones((H, W), np.float32)
        raw = lambda tt: refine.evaluate(stray, tt)["total"] * float(tt["w"].sum()) - \
            refine.evaluate([], tt)["total"] * float(tt["w"].sum())
        self.assertGreater(raw(t), 2 * raw(flat))

    def test_calibrate_matches_draft_ink(self):
        t = make_target()
        strokes = draft()[0][1:3]                      # wenig Tinte: die Grenze der Vorlage wird nicht erreicht
        c = refine.calibrate(t, strokes)
        ink = float((t["w"] * np.minimum(refine._ink(strokes, PEN, (H, W)), 1)).sum())
        self.assertAlmostEqual(float((t["w"] * c["T"]).sum()), ink, delta=0.01 * ink)


class IncrementalTest(unittest.TestCase):
    def test_propose_matches_full_recompute(self):
        t = refine.calibrate(make_target(), draft()[0])
        cv = refine.Canvas(t, *draft())
        self.assertAlmostEqual(cv.parts()["total"], refine.evaluate(cv.strokes, t)["total"], places=6)
        rng = np.random.default_rng(1)
        for step in range(60):
            i = int(rng.integers(len(cv.strokes)))
            kind = cv.kinds[i]
            name = ["shift", "bump", "smooth", "trim", "remove"][step % 5] if kind != "line" else "bump"
            new = refine.make_move(cv.strokes[i], kind if kind != "fixed" else "detail", name, rng, PEN, 1.0, t["field"])
            if new is False or (new is None and len(cv.strokes) < 3):
                continue
            res = cv.propose(i, new if new is None else refine._clip(new, W, H))
            if res is None:
                continue
            before = cv.loss()
            delta, ch = res
            cv.apply(ch)
            self.assertAlmostEqual(cv.loss(), before + delta, places=4)
        incremental = cv.loss()
        cv.recompute()
        self.assertAlmostEqual(incremental / cv.norm, cv.loss() / cv.norm, places=5)
        self.assertAlmostEqual(cv.parts()["total"], refine.evaluate(cv.strokes, t)["total"], places=5)

    def test_add_new_stroke(self):
        t = refine.calibrate(make_target(), draft()[0])
        cv = refine.Canvas(t, *draft())
        n = len(cv.strokes)
        delta, ch = cv.propose(None, hline(70, 35, 85), "hatch")
        self.assertLess(delta, 0)                      # Schatten fehlt dort -> neue Schraffur hilft
        cv.apply(ch)
        self.assertEqual(len(cv.strokes), n + 1)
        self.assertEqual(cv.kinds[-1], "hatch")


class MovesTest(unittest.TestCase):
    def setUp(self):
        self.rng = np.random.default_rng(0)
        self.q = np.stack([np.linspace(10, 90, 20), 50 + 5 * np.sin(np.linspace(0, 3, 20))], 1)

    def test_shift_keeps_shape(self):
        new = refine.move_shift(self.q, self.rng, PEN)
        d = new - self.q
        self.assertTrue(np.allclose(d, d[0]))
        self.assertLessEqual(np.linalg.norm(d[0]), PEN + 1e-9)

    def test_bump_moves_only_a_window(self):
        new = refine.move_bump(self.q, self.rng, PEN)
        moved = np.linalg.norm(new - self.q, axis=1)
        self.assertLessEqual(moved.max(), PEN + 1e-9)
        self.assertGreater((moved < 1e-9).sum(), 0)

    def test_smooth_keeps_ends(self):
        new = refine.move_smooth(self.q)
        self.assertTrue(np.allclose(new[[0, -1]], self.q[[0, -1]]))

    def test_trim_shortens_by_fraction(self):
        L = vision.poly_len(self.q)
        for from_end in (False, True):
            new = refine.trim(self.q, 0.25, from_end)
            self.assertAlmostEqual(vision.poly_len(new), 0.75 * L, delta=0.01 * L)
        self.assertTrue(np.allclose(refine.trim(self.q, 0.25, True)[0], self.q[0]))

    def test_extend_follows_field(self):
        field = make_target()["field"]
        new = refine.move_extend(self.q, self.rng, 1.0, field)
        self.assertGreater(vision.poly_len(new), vision.poly_len(self.q))

    def test_lines_are_never_removed(self):
        names = [m for m, _ in refine.MOVES["line"]]
        self.assertNotIn("remove", names)
        self.assertNotIn("trim", names)
        self.assertNotIn("fixed", refine.MOVES)


class RefineTest(unittest.TestCase):
    def run_refine(self, **kw):
        strokes, kinds = draft()
        t = make_target()
        args = dict(iters=400, seconds=30, seed=2, flow_field=t["field"], plan_fn=plan_fn)
        args.update(kw)
        return strokes, kinds, t, refine.refine(strokes, kinds, t, 1.0, **args)

    def test_improves_and_keeps_fixed_strokes(self):
        strokes, kinds, t, (out, out_kinds, rep) = self.run_refine()
        self.assertLess(rep["after"]["total"] + rep["after"]["struct"], rep["before"]["total"])
        # Die Merge-Strafe (zwei verschmolzene Linien) wird kleiner
        self.assertLess(rep["after"]["merge"], rep["before"]["merge"])
        # „Augen“ bleiben unverändert erhalten, die Kontur ebenso vorhanden
        fixed = [q for q, k in zip(out, out_kinds) if k == "fixed"]
        self.assertEqual(len(fixed), 1)
        self.assertTrue(np.allclose(fixed[0], strokes[4]))
        self.assertEqual(out_kinds.count("line"), 1)

    def test_time_budget_is_respected(self):
        strokes, kinds = draft()
        full = plan_fn(strokes)
        budget = full * 0.85
        _, _, _, (out, _, rep) = self.run_refine(max_ms=budget)
        self.assertLessEqual(plan_fn(out), budget + 1e-6)
        self.assertEqual(rep["plot_ms_after"], round(plan_fn(out)))

    def test_default_budget_is_draft_time(self):
        strokes, _, _, (out, _, rep) = self.run_refine()
        self.assertLessEqual(plan_fn(out), plan_fn(strokes) + 1e-6)
        self.assertEqual(rep["budget_ms"], round(plan_fn(strokes)))

    def test_best_variant_is_kept(self):
        # Mit sehr hoher Temperatur nimmt die Suche fast jede Änderung an (Zufallsweg, der oft schlechter endet).
        # Zurückgegeben werden muss trotzdem der beste gesehene Stand, nie etwas Schlechteres als der Entwurf.
        old = refine.T_START
        refine.T_START = 1e9
        try:
            strokes, kinds, t, (out, out_kinds, rep) = self.run_refine(iters=300)
        finally:
            refine.T_START = old
        before = rep["before"]["total"] + rep["before"]["struct"]
        after = rep["after"]["total"] + rep["after"]["struct"]
        best_seen = min(v for _, v in rep["best_history"])
        self.assertLessEqual(after, before + 1e-9)
        self.assertAlmostEqual(after, best_seen, places=5)
        # und die zurückgegebene Zeichnung ist wirklich die bewertete
        cal = refine.calibrate(t, strokes)
        self.assertAlmostEqual(refine.evaluate(out, cal)["total"], rep["after"]["total"], places=5)

    def test_iteration_limit(self):
        _, _, _, (_, _, rep) = self.run_refine(iters=25)
        self.assertLessEqual(rep["iterations"], 25)

    def test_time_limit(self):
        _, _, _, (_, _, rep) = self.run_refine(iters=10 ** 9, seconds=0.5)
        self.assertLess(rep["seconds"], 5)


class ClassifyTest(unittest.TestCase):
    def test_kinds(self):
        t = make_target()
        t["keep"] = t["eye"]
        t["face"] = np.zeros((H, W), bool)
        t["face"][15:100, 30:100] = True
        strokes = [hline(28, 45, 65),                  # im Auge -> bleibt
                   hline(60, 40, 90),                  # Schraffur im Gesicht -> nur leicht verschieben
                   hline(130, 10, 20),                 # kurzer Detailstrich außerhalb
                   hline(130, 5, 120),                 # lange Kontur außerhalb
                   hline(140, 20, 60)]                 # Schraffur außerhalb
        self.assertEqual(refine.classify(strokes, 4, t), ["fixed", "line", "detail", "line", "hatch"])


class DefaultOffTest(unittest.TestCase):
    def test_make_defaults_to_previous_behaviour(self):
        p = inspect.signature(oneline.make).parameters
        self.assertIs(p["refine"].default, False)
        self.assertIsNone(p["max_plot_min"].default)


if __name__ == "__main__":
    unittest.main()
