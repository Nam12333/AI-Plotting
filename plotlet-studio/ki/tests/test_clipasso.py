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


if __name__ == "__main__":
    unittest.main()
