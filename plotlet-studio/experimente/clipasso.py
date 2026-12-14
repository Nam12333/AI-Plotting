"""Experiment: CLIPasso für Porträts auf dem Stiftplotter messen.

Das Verfahren steht in ki/clipasso.py (auch als Porträt-Stil in der App): ein Nachbau von Vinker et al.,
„CLIPasso: Semantically-Aware Object Sketching“ (SIGGRAPH 2022) nach dem Paper, ohne den Original-Code
(Lizenz CC BY-NC-SA) und ohne diffvg. Gemessen werden drei Varianten:

  * Paper:        Grundverfahren (64 Striche, Start aus der Salienzkarte, 2000 Schritte)
  * Schnell:      dazu eigener Rasterizer, früher Stopp, Gesichtsansicht, Strafe für überlagerte Tinte
  * Aus Entwurf:  wie Schnell, aber Start aus dem Porträt mit Stiftheben (Augen, Mund, Brauen bleiben)

Dieselbe Auswertung wie in vergleich/vergleich.py (gleiche Vorlage, Bewertung, SFace, Plotzeit wie in der App).
Zum Vergleich wird der Entwurf B (Stiftheben) desselben Bildes mitgerechnet.

Aufruf (aus plotlet-studio):
    ki\\.venv\\Scripts\\python experimente\\clipasso.py [--bilder person_01 astronaut] [--iter 2000]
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
import oneline  # noqa: E402
import plotplan  # noqa: E402
import refine  # noqa: E402
import vergleich  # noqa: E402
import vision  # noqa: E402

VARIANTS = [("Paper", dict(paper=True)), ("Schnell", dict()), ("Aus Entwurf", dict(start="draft"))]


def prepare(img_bgr, device, base):
    """Vorlage und Entwurf B (Stiftheben) im gleichen Zuschnitt wie alle Varianten."""
    captured = {}
    real = refine.refine

    def capture(strokes, kinds, target, scale, **kw):
        captured.update(target=target, draft=strokes)
        return strokes, kinds, {"budget_ms": 1e12}
    refine.refine = capture
    try:
        r = oneline.make(img_bgr, device, **dict(base, counts=(vergleich.POINTS,), style="penlift", refine=True))
    finally:
        refine.refine = real
    draft = [np.asarray(q, np.float64) for q in captured["draft"]]
    return {"W": r["w"], "H": r["h"], "photo": vision.decode_image(r["photo"]), "draft": draft,
            "target": refine.calibrate(captured["target"], draft), "pen_px": r["variants"][0]["pen_px"]}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--bilder", nargs="*", default=vergleich.DEFAULT_IMAGES)
    ap.add_argument("--iter", type=int, default=2000, help="höchstens so viele Schritte je Skizze")
    ap.add_argument("--cpu-probe", type=int, default=0, help="nur Zeit je Schritt auf der CPU messen (so viele Schritte)")
    a = ap.parse_args()
    base = dict(pen_mm=vergleich.PEN_MM, width_mm=vergleich.WIDTH_MM, height_mm=vergleich.HEIGHT_MM, seed=vergleich.SEED)
    if a.cpu_probe:
        dev = torch.device("cpu")
        img = vergleich.load(a.bilder[0])
        for key, opts in VARIANTS[:2]:
            t0 = time.perf_counter()
            clipasso.make(img, dev, iters=a.cpu_probe, **dict(base, **opts))
            dt = (time.perf_counter() - t0) / a.cpu_probe
            print(f"CPU, {key}: {dt:.2f} s je Schritt (mit Vorbereitung) -> {a.iter} Schritte ca. {dt * a.iter / 60:.0f} min")
        return
    dev = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    det, rec = vergleich.face_models()
    clipasso.make(vergleich.load(a.bilder[0]), dev, iters=2, **base)       # Modelle laden
    rows = []
    for name in a.bilder:
        img = vergleich.load(name)
        p = prepare(img, dev, base)
        W, H, pen_px, tgt = p["W"], p["H"], p["pen_px"], p["target"]
        det.setInputSize((W, H))
        _, faces = det.detect(p["photo"])
        row = faces[np.argmax(faces[:, 2] * faces[:, 3])] if faces is not None else None
        f_photo = vergleich.sface(rec, p["photo"], row) if row is not None else None
        panels = [vergleich.label(cv2.resize(p["photo"], (W * 2, H * 2), interpolation=cv2.INTER_CUBIC), "Vorlage")]
        variants = [("B", "Stiftheben", p["draft"], None, None)]
        for key, opts in VARIANTS:
            t0 = time.perf_counter()
            r = clipasso.make(img, dev, iters=a.iter, **dict(base, **opts))
            if dev.type == "cuda":
                torch.cuda.synchronize()
            dt = time.perf_counter() - t0
            if (r["w"], r["h"]) != (W, H):
                raise SystemExit("Zuschnitt weicht ab")
            v = r["variants"][0]
            variants.append((key, f"CLIPasso {key}", [np.asarray(q) for q in v["polys"]], dt, v["steps"]))
        for key, title, polys, dt, steps in variants:
            st = plotplan.plan(polys, W, H, pen_lift=True)
            ev, ev_feat = refine.evaluate(polys, tgt), refine.evaluate(polys, tgt, tgt["feat"])
            sim = vergleich.cos(f_photo, vergleich.sface(rec, oneline.render_strokes(polys, W, H, 1, pen_px), row)) \
                if row is not None else float("nan")
            rows.append({"bild": name, "variante": key, "strecke_m": round(st["draw_mm"] / 1000, 2),
                         "leerfahrt_m": round(st["travel_mm"] / 1000, 2), "hebungen": st["lifts"],
                         "plotzeit_min": round(st["minutes"], 2), "rechenzeit_s": "" if dt is None else round(dt, 1),
                         "schritte": "" if steps is None else steps,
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
    write_table(rows, a, torch.cuda.get_device_name(0) if dev.type == "cuda" else "CPU")


def write_table(rows, a, gpu):
    cols = [("strecke_m", "Strecke (m)", 2), ("leerfahrt_m", "Leerfahrt (m)", 2), ("hebungen", "Hebungen", 0),
            ("plotzeit_min", "Plotzeit (min)", 1), ("rechenzeit_s", f"Rechenzeit {gpu} (s)", 1), ("schritte", "Schritte", 0),
            ("fehler_gesamt", "Fehler gesamt", 4), ("fehler_augen_mund", "Fehler Augen/Mund", 4),
            ("ueberlappung", "davon Überlappung", 4), ("sface", "SFace-Ähnlichkeit", 3)]

    def mean(sel, c, d):
        vals = [r[c] for r in sel if r[c] != ""]
        return f"{np.mean(vals):.{d}f}" if vals else "–"
    lines = ["# Experiment: CLIPasso (nachgebaut, ohne diffvg)", "",
             f"Höchstens {a.iter} Schritte je Skizze. Gleiche Bilder, Karte, Stift und Vorlage wie in `vergleich/ERGEBNISSE.md`. "
             "B = Porträt mit Stiftheben (Rechenzeit siehe dort). Rechenzeit einschließlich Zuschnitt, Freistellen und "
             "(bei „Aus Entwurf“) dem Entwurf selbst.", "",
             "## Mittelwerte", "",
             "| Variante | " + " | ".join(c[1] for c in cols) + " |", "|---|" + "---|" * len(cols)]
    for key in dict.fromkeys(r["variante"] for r in rows):
        sel = [r for r in rows if r["variante"] == key]
        lines.append(f"| {key} | " + " | ".join(mean(sel, c, d) for c, _, d in cols) + " |")
    lines += ["", "## SFace je Bild", "", "| Bild | " + " | ".join(dict.fromkeys(r["variante"] for r in rows)) + " |",
              "|---|" + "---|" * len(dict.fromkeys(r["variante"] for r in rows))]
    for name in dict.fromkeys(r["bild"] for r in rows):
        lines.append(f"| {name} | " + " | ".join(f"{r['sface']:.3f}" for r in rows if r["bild"] == name) + " |")
    lines += ["", "Bilder: `clipasso_<bild>.png` (Vorlage | B | Paper | Schnell | Aus Entwurf). Rohdaten: `clipasso_messwerte.csv`."]
    (HERE / "CLIPASSO.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
