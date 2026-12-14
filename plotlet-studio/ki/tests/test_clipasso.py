"""CLIPasso-Porträt (ki/clipasso.py, /api/clipasso): Teile, die ohne Modelle und Grafikkarte prüfbar sind.

Aufruf (aus plotlet-studio):  ki\\.venv\\Scripts\\python -m unittest discover -s ki/tests -v"""
import sys
import unittest
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import clipasso  # noqa: E402


class ClipassoTest(unittest.TestCase):
    def test_init_strokes_follow_saliency(self):
        sal = np.zeros((clipasso.SIZE, clipasso.SIZE))
        sal[100:120, 50:70] = 1                       # nur hier dürfen Striche beginnen
        sal /= sal.sum()
        pts = clipasso.init_strokes(sal, 30, np.random.default_rng(0))
        self.assertEqual(pts.shape, (30, 4, 2))
        self.assertTrue(((pts[:, 0, 0] >= 50) & (pts[:, 0, 0] <= 70)).all())
        self.assertTrue(((pts[:, 0, 1] >= 100) & (pts[:, 0, 1] <= 120)).all())
        # Kontrollpunkte als kleine Zufallsschritte (höchstens 3 × 5 % der Bildgröße)
        self.assertLessEqual(np.abs(pts[:, 3] - pts[:, 0]).max(), 3 * 0.05 * clipasso.SIZE + 1e-3)

    def test_xdog_marks_edges(self):
        img = np.full((64, 64), 255, np.uint8)
        img[:, 32:] = 0
        e = clipasso.xdog(img)
        self.assertGreater(e[:, 28:36].max(), 0.5)    # an der Kante
        self.assertLess(e[:, :10].max(), 0.1)         # auf glatter Fläche nicht

    def test_fit_cubic_reproduces_curve(self):
        # Punkte einer bekannten Bézier-Kurve -> angepasste Kurve liegt praktisch darauf
        true = np.array([[10, 10], [30, 60], [70, 60], [90, 10]], float)
        p = clipasso.sample_cubics(true[None], per=25)[0]
        fit = clipasso.fit_cubic(p)
        self.assertTrue(np.allclose(fit[[0, 3]], true[[0, 3]]))
        dense = clipasso.sample_cubics(fit[None], per=400)[0]           # Abstand jedes Punkts zur angepassten Kurve
        dist = np.linalg.norm(p[:, None] - dense[None], axis=2).min(1)
        self.assertLess(dist.max(), 1.0)

    def test_split_poly_keeps_shape(self):
        p = np.stack([np.linspace(0, 100, 51), np.zeros(51)], 1)
        pieces = clipasso.split_poly(p, 12)
        self.assertEqual(len(pieces), 9)
        for a, b in zip(pieces[:-1], pieces[1:]):
            self.assertTrue(np.allclose(a[-1], b[0]))                  # Stücke schließen lückenlos an
        self.assertTrue(np.allclose(pieces[0][0], p[0]) and np.allclose(pieces[-1][-1], p[-1]))

    def test_segments_as_cubics_are_exact(self):
        q = np.array([[0, 0], [10, 0], [10, 10]], float)
        c = clipasso.segments_as_cubics(q)
        self.assertEqual(c.shape, (2, 4, 2))
        s = clipasso.sample_cubics(c, per=5)
        self.assertTrue(np.allclose(s[0, :, 1], 0) and np.allclose(s[1, :, 0], 10))

    def test_fast_renderer_matches_clipdraw(self):
        import torch
        import clipdraw
        dev = torch.device("cpu")
        pts = torch.tensor([[[5, 5], [20, 40], [40, 40], [58, 10]], [[10, 50], [25, 45], [35, 55], [50, 50]]], dtype=torch.float32)
        ref = clipdraw.Renderer(64, dev).render(pts, 1.0)
        fast, overlap = clipasso.FastRenderer(64, dev).render(pts, 1.0)
        self.assertLess(float((ref - fast).abs().max()), 1e-3)
        self.assertLess(float(overlap.max()), 0.2)                     # die zwei Striche kreuzen sich nur kurz
        double, overlap2 = clipasso.FastRenderer(64, dev).render(torch.cat([pts[:1], pts[:1]]), 1.0)
        self.assertGreater(float(overlap2.sum()), 10 * float(overlap.sum()))   # Strich doppelt: viel Tinte auf Tinte

    def test_server_refuses_without_gpu(self):
        import torch
        from fastapi import HTTPException
        import server
        old = server.DEVICE
        server.DEVICE = torch.device("cpu")
        try:
            with self.assertRaises(HTTPException) as cm:
                server.start_clipasso(server.ClipassoReq(image="data:image/png;base64,"))
            self.assertEqual(cm.exception.status_code, 400)
            self.assertIn("Grafikkarte", cm.exception.detail)
        finally:
            server.DEVICE = old

    def test_identity_alignment_and_loss(self):
        """Versuch Identitätsziel: Ausrichtung auf die ArcFace-Zielpunkte und Verlust 0 bei gleichem Bild."""
        import torch
        m = clipasso.arc_matrix(clipasso.ARC_TEMPLATE * 2)   # Punkte doppelt so groß -> Faktor 0,5, keine Verschiebung
        np.testing.assert_allclose(m, [[0.5, 0, 0], [0, 0.5, 0]], atol=1e-4)
        img = torch.ones(1, 3, clipasso.SIZE, clipasso.SIZE)
        img[..., 90:130, 80:140] = 0.2                       # dunkle Fläche als "Gesicht"
        net = lambda x: x.mean(1).flatten(1)                 # noqa: E731  Platzhalter statt ArcFace
        ident = clipasso.Identity(net, clipasso.ARC_TEMPLATE * 2, img, torch.device("cpu"), blur=0, n_aug=0)
        self.assertAlmostEqual(float(ident(img[0, 0])), 0.0, places=4)
        self.assertGreater(float(ident(torch.ones(clipasso.SIZE, clipasso.SIZE) * 0.9)), 0.01)


if __name__ == "__main__":
    unittest.main()
