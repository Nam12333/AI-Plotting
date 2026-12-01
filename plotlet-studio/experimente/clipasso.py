"""Experiment (nicht Teil der App): CLIPasso für Porträts auf dem Stiftplotter.

Nachbau des Verfahrens aus Vinker et al., „CLIPasso: Semantically-Aware Object Sketching“ (SIGGRAPH 2022)
nach dem Paper, ohne den Original-Code (Lizenz CC BY-NC-SA) und ohne diffvg. Das Verfahren selbst steht in
ki/clipasso.py (auch als Porträt-Stil in der App); dieses Skript misst es wie vergleich/vergleich.py.

  * Striche: kubische Bézier-Kurven (4 Kontrollpunkte), Breite 1,5 px bei 224 px, schwarz auf weiß
  * Start: Punkte aus einer Salienzkarte. Abweichung vom Paper: statt der Relevanzkarte des ViT-B/32
    (Chefer et al.) der Gradient des CLIP-Bildmerkmals nach dem Bild, geglättet, mal einer XDoG-Kantenkarte
  * Hintergrund weiß (Personen-Segmentierung aus oneline statt U2-Net)
  * Verlust: L2 auf den Zwischenschichten 2 und 3 von CLIP RN101 (geometrisch) + 0,1 × (1 − Kosinus) der
    CLIP-Bildmerkmale (semantisch), je über 4 gemeinsame Augmentierungen (Perspektive, Ausschnitt)
  * Adam, Lernrate 1,0

Danach dieselbe Auswertung wie in vergleich/vergleich.py (gleiche Vorlage, Bewertung, SFace, Plotzeit wie
in der App). Zum Vergleich wird der Entwurf B (Stiftheben) desselben Bildes mitgerechnet.

Aufruf (aus plotlet-studio):
    ki\\.venv\\Scripts\\python experimente\\clipasso.py [--striche 32 64] [--iter 1000] [--bilder person_01 astronaut]
    ki\\.venv\\Scripts\\python experimente\\clipasso.py --cpu-probe 10     (misst nur die Zeit je Schritt auf der CPU)"""
import argparse
import csv
import sys
import time
from pathlib import Path

import cv2
import numpy as np
import torch

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(ROOT / "ki"))
sys.path.insert(0, str(ROOT / "vergleich"))
import clipasso  # noqa: E402
import clipdraw  # noqa: E402
import oneline  # noqa: E402
import plotplan  # noqa: E402
import refine  # noqa: E402
import vergleich  # noqa: E402
import vision  # noqa: E402

SIZE = clipasso.SIZE
load_rn101 = clipasso.load_rn101


def run_clipasso(v, img, n_strokes, iters, device, seed=0):
    """Wie im Paper mit 1,5 px Strichbreite bei 224 px (die App nimmt die echte Stiftbreite)."""
    return clipasso.sketch(v, img, n_strokes, iters, device, seed=seed, width=1.5)


def prepare(img_bgr, device, base):
    """Gleicher Zuschnitt wie das Porträt (make), Hintergrund weiß, quadratisch auf 224 px.
    Liefert dazu Vorlage, Entwurf B und Lage im Porträt."""
    captured = {}
    real = refine.refine

    def capture(strokes, kinds, target, scale, **kw):
        captured.update(target=target, draft=strokes)
        return strokes, kinds, {"budget_ms": 1e12}
    refine.refine = capture
    try:
        r = oneline.make(img_bgr, device, **dict(base, style="penlift", refine=True))
    finally:
        refine.refine = real
    W, H = r["w"], r["h"]
    photo = vision.decode_image(r["photo"])
    mask = oneline.person_mask(photo, device)
    white = (photo * mask[..., None] + 255 * (1 - mask[..., None])).astype(np.uint8)
    S = max(W, H)
    ox, oy = (S - W) // 2, (S - H) // 2
    sq = np.full((S, S, 3), 255, np.uint8)
    sq[oy:oy + H, ox:ox + W] = white
    rgb = cv2.cvtColor(cv2.resize(sq, (SIZE, SIZE), interpolation=cv2.INTER_AREA), cv2.COLOR_BGR2RGB)
    img = torch.from_numpy(rgb).float().div(255).permute(2, 0, 1)[None].to(device)
    draft = [np.asarray(q, np.float64) for q in captured["draft"]]
    return {"W": W, "H": H, "photo": photo, "img": img, "S": S, "off": np.array([ox, oy]),
            "target": refine.calibrate(captured["target"], draft), "draft": draft,
            "pen_px": r["variants"][0]["pen_px"]}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--bilder", nargs="*", default=vergleich.DEFAULT_IMAGES)
    ap.add_argument("--striche", nargs="*", type=int, default=[32, 64])
    ap.add_argument("--iter", type=int, default=1000)
    ap.add_argument("--cpu-probe", type=int, default=0, help="nur Zeit je Schritt auf der CPU messen (so viele Schritte)")
    a = ap.parse_args()
    base = dict(counts=(vergleich.POINTS,), pen_mm=vergleich.PEN_MM, width_mm=vergleich.WIDTH_MM,
                height_mm=vergleich.HEIGHT_MM, seed=vergleich.SEED)
    if a.cpu_probe:
        dev = torch.device("cpu")
        v = load_rn101(dev)
        p = prepare(vergleich.load(a.bilder[0]), dev, base)
        for n in a.striche:
            t0 = time.perf_counter()
            run_clipasso(v, p["img"], n, a.cpu_probe, dev)
            dt = (time.perf_counter() - t0) / a.cpu_probe
            print(f"CPU, {n} Striche: {dt:.2f} s je Schritt -> {a.iter} Schritte ca. {dt * a.iter / 60:.0f} min")
        return
    dev = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    det, rec = vergleich.face_models()
    v = load_rn101(dev)
    rows = []
    for name in a.bilder:
        p = prepare(vergleich.load(name), dev, base)
        W, H, pen_px, tgt = p["W"], p["H"], p["pen_px"], p["target"]
        det.setInputSize((W, H))
        _, faces = det.detect(p["photo"])
        row = faces[np.argmax(faces[:, 2] * faces[:, 3])] if faces is not None else None
        f_photo = vergleich.sface(rec, p["photo"], row) if row is not None else None
        panels = [vergleich.label(cv2.resize(p["photo"], (W * 2, H * 2), interpolation=cv2.INTER_CUBIC), "Vorlage")]
        variants = [("B", "Stiftheben", p["draft"], 0.0)]
        for n in a.striche:
            t0 = time.perf_counter()
            pts = run_clipasso(v, p["img"], n, a.iter, dev)
            if dev.type == "cuda":
                torch.cuda.synchronize()
            dt = time.perf_counter() - t0
            polys = [np.asarray(q) * p["S"] / SIZE - p["off"] for q in clipdraw.sample_polylines(pts)]
            variants.append((f"CLIPasso {n}", f"CLIPasso {n} Striche", polys, dt))
        for key, title, polys, dt in variants:
            st = plotplan.plan(polys, W, H, pen_lift=True)
            ev, ev_feat = refine.evaluate(polys, tgt), refine.evaluate(polys, tgt, tgt["feat"])
            sim = vergleich.cos(f_photo, vergleich.sface(rec, oneline.render_strokes(polys, W, H, 1, pen_px), row)) \
                if row is not None else float("nan")
            rows.append({"bild": name, "variante": key, "strecke_m": round(st["draw_mm"] / 1000, 2),
                         "leerfahrt_m": round(st["travel_mm"] / 1000, 2), "hebungen": st["lifts"],
                         "plotzeit_min": round(st["minutes"], 2), "rechenzeit_s": round(dt, 1),
                         "fehler_gesamt": round(ev["total"], 5), "fehler_augen_mund": round(ev_feat["total"], 5),
                         "ueberlappung": round(ev["merge"], 5), "sface": round(sim, 3)})
            panels.append(vergleich.label(oneline.render_strokes(polys, W, H, 2, pen_px), title))
            print(rows[-1], flush=True)
        sheet = np.hstack([np.pad(q, ((0, 0), (0, 6), (0, 0)), constant_values=200) for q in panels])
        cv2.imwrite(str(HERE / f"clipasso_{name}.png"), cv2.resize(sheet, None, fx=0.5, fy=0.5, interpolation=cv2.INTER_AREA),
                    [cv2.IMWRITE_PNG_COMPRESSION, 9])
    with open(HERE / "clipasso_messwerte.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, list(rows[0].keys()))
        w.writeheader()
        w.writerows(rows)
    gpu = torch.cuda.get_device_name(0) if dev.type == "cuda" else "CPU"
    cols = [("strecke_m", "Strecke (m)", 2), ("leerfahrt_m", "Leerfahrt (m)", 2), ("hebungen", "Hebungen", 0),
            ("plotzeit_min", "Plotzeit (min)", 1), ("rechenzeit_s", f"Rechenzeit {gpu} (s)", 1),
            ("fehler_gesamt", "Fehler gesamt", 4), ("fehler_augen_mund", "Fehler Augen/Mund", 4),
            ("ueberlappung", "davon Überlappung", 4), ("sface", "SFace-Ähnlichkeit", 3)]
    keys = list(dict.fromkeys(r["variante"] for r in rows))
    lines = ["# Experiment: CLIPasso (nachgebaut, ohne diffvg)", "",
             f"{a.iter} Schritte je Skizze, Striche: {', '.join(map(str, a.striche))}. Gleiche Bilder, Karte, Stift und Vorlage "
             "wie in `vergleich/ERGEBNISSE.md`; B = Entwurf mit Stiftheben (Rechenzeit dort, hier nicht gemessen).", "",
             "| Variante | " + " | ".join(c[1] for c in cols) + " |", "|---|" + "---|" * len(cols)]
    for k in keys:
        sel = [r for r in rows if r["variante"] == k]
        lines.append(f"| {k} | " + " | ".join("–" if k == "B" and c == "rechenzeit_s" else f"{np.mean([r[c] for r in sel]):.{d}f}"
                                              for c, _, d in cols) + " |")
    lines += ["", "Bilder: `clipasso_<bild>.png` (Vorlage | B | CLIPasso). Rohdaten: `clipasso_messwerte.csv`."]
    (HERE / "CLIPASSO.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
