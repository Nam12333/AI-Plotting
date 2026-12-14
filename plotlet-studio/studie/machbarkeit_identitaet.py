"""Machbarkeitstest: CLIPasso aus Entwurf mit zusätzlichem Identitätsziel (ArcFace), bewertet mit SFace.

Kein Teil der vorregistrierten Studie (studie/README.md). Fragen:
  1. Steigt die Ähnlichkeit beim unabhängigen Netz SFace, wenn ArcFace mitoptimiert wird?
  2. Wie viel des Gewinns bei ArcFace (Optimierungsnetz) kommt bei SFace an? (Optimieren auf die Prüfung)
Gleiche Gesichter, gleicher Seed, gleiche Einstellungen wie Verfahren D der Studie; nur id_w ändert sich.
Bezug für den Rang: die 48 Fotomerkmale der Studie (studie/ergebnisse/merkmale/foto_XX.npz).

Aufruf (aus plotlet-studio):
    ki\\.venv\\Scripts\\python studie\\machbarkeit_identitaet.py [--gesichter 0 1 2 3 4] [--gewichte 0 0.5 2]"""
import argparse
import csv
import sys
import time
from pathlib import Path

import cv2
import numpy as np
import torch

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import studie as S  # noqa: E402
from studie import clipasso, oneline, vergleich, vision  # noqa: E402

OUT = S.OUT / "machbarkeit"
FIELDS = ["idx", "id_w", "lauf", "sface", "rang", "arcface", "clipl", "id_start", "id_ende", "plotzeit_min", "striche",
          "schritte", "sekunden", "bezug_ok"]


def arc_cos(net, draw, photo, row, dev):
    """ArcFace-Ähnlichkeit der fertigen Zeichnung, ausgerichtet über die Gesichtspunkte des Fotos (wie SFace)."""
    m = clipasso.arc_matrix(row[4:14])
    crops = [cv2.warpAffine(im, m, (112, 112), flags=cv2.INTER_AREA, borderValue=(255, 255, 255)) for im in (draw, photo)]
    x = torch.from_numpy(np.stack([cv2.cvtColor(c, cv2.COLOR_BGR2RGB) for c in crops])).float().div(255)
    with torch.no_grad():
        e = clipasso.arc_embed(net, x.permute(0, 3, 1, 2).to(dev))
    return float(e[0] @ e[1])


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--gesichter", type=int, nargs="+", default=[0, 1, 2, 3, 4])
    ap.add_argument("--gewichte", type=float, nargs="+", default=[0.0, 0.5, 2.0])
    ap.add_argument("--lauf", type=int, default=1, help="Wiederholung desselben Laufs (Rauschen der Grafikkarte)")
    a = ap.parse_args()
    dev = torch.device("cuda")
    OUT.mkdir(parents=True, exist_ok=True)
    meter = S.Meter(dev)
    net = clipasso.load_arcface(dev)
    gallery = np.stack([np.load(S.OUT / "merkmale" / f"foto_{i:02d}.npz")["sface"] for i in range(S.N_FACES)])
    gallery = gallery / np.linalg.norm(gallery, axis=1, keepdims=True)
    path = OUT / "ergebnisse.csv"
    new = not path.exists()
    with open(path, "a", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, FIELDS)
        if new:
            w.writeheader()
        for idx in a.gesichter:
            img = cv2.imread(str(S.IMG / f"person_{idx:02d}.jpg"))
            for id_w in a.gewichte:
                t0 = time.perf_counter()
                r = clipasso.make(img, dev, start="draft", seed=0, strokes=64, iters=2000, id_w=id_w, id_track=True,
                                  **S.CARD)
                secs = time.perf_counter() - t0
                v = r["variants"][0]
                photo = vision.decode_image(r["photo"])
                row = meter.face_row(photo)
                P = {"W": r["w"], "H": r["h"], "photo": photo, "row": row, "pen_px": v["pen_px"],
                     "tgt": {"T": np.zeros((1, 1))}}
                P["f_photo"] = vergleich.sface(meter.rec, photo, row)
                P["c_photo"] = meter.clip_feat(photo)
                m, fs, _ = meter.measure(P, v["polys"], True)
                sims = gallery @ (fs / np.linalg.norm(fs))
                arr = [np.asarray(p, np.float64) for p in v["polys"] if len(p) >= 2]
                draw = oneline.render_strokes(arr, r["w"], r["h"], 1, v["pen_px"])
                cv2.imwrite(str(OUT / (f"person_{idx:02d}_id{id_w:g}" + ("" if a.lauf == 1 else f"_lauf{a.lauf}") + ".png")), draw)
                cv2.imwrite(str(OUT / f"person_{idx:02d}_foto.jpg"), photo)
                h = v["history"]
                res = {"idx": idx, "id_w": id_w, "lauf": a.lauf, "sface": m["sface"], "rang": int(1 + (sims > sims[idx]).sum()),
                       "arcface": round(arc_cos(net, draw, photo, row, dev), 5), "clipl": m["clipl"],
                       "id_start": h[0][3], "id_ende": h[-1][3], "plotzeit_min": m["plotzeit_min"],
                       "striche": m["striche"], "schritte": v["steps"], "sekunden": round(secs, 1),
                       # Gleicher Zuschnitt wie in der Studie? (Fotomerkmal fast identisch mit dem gespeicherten)
                       "bezug_ok": int(float(gallery[idx] @ (P["f_photo"] / np.linalg.norm(P["f_photo"]))) > 0.99)}
                w.writerow(res)
                f.flush()
                print(f"[{time.strftime('%H:%M:%S')}] person_{idx:02d} id_w={id_w:g}: sface={res['sface']:.3f} "
                      f"rang={res['rang']} arcface={res['arcface']:.3f} plot={res['plotzeit_min']:.2f} min "
                      f"{secs:.0f} s", flush=True)
                torch.cuda.empty_cache()


if __name__ == "__main__":
    main()
