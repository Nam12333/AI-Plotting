"""Vergleich: eine durchgehende Linie (A), Stiftheben (B), Stiftheben + Verbesserungsschleife (C).

Gleiche Bilder, gleiche Karte (Postkarte, Standard-Einstellungen der App), gleicher Stift (0,5 mm), gleiche Seeds.
Pro Bild und Variante: gezeichnete Strecke, Leerfahrt, Hebungen, Plotzeit (Schätzung wie in der App),
Rechenzeit, Bewertung (gesamt und Augen/Mund) und als unabhängige Prüfung die Ähnlichkeit zum Foto laut
Gesichtserkennung SFace (wird von der Schleife nicht optimiert). Dazu ein Bild je Foto:
Vorlage | A | B | C in echter Stiftbreite.

Aufruf (aus plotlet-studio, rechnet auf der CPU):
    ki\\.venv\\Scripts\\python vergleich\\vergleich.py [--sekunden 20] [--iter 4000] [--bilder person_01 astronaut]

Testbilder: KI-generierte Gesichter aus docs/auswertung/testbilder (keine echten Personen) und
skimage.data.astronaut() (NASA-Foto, gemeinfrei)."""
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
import oneline  # noqa: E402
import plotplan  # noqa: E402
import refine  # noqa: E402
import vision  # noqa: E402
from paths import MODELS_DIR  # noqa: E402

DEV = torch.device("cpu")
S = plotplan.settings()
R = plotplan.safe_rect(S)
WIDTH_MM, HEIGHT_MM = (R["x1"] - R["x0"]) / S["stepsPerMm"], (R["y1"] - R["y0"]) / S["stepsPerMm"]
PEN_MM, POINTS, SEED = 0.5, 2200, 0
DEFAULT_IMAGES = ["person_01", "person_03", "person_05", "person_09", "person_12", "person_20", "astronaut"]
VARIANTS = [("A", "Eine Linie", dict(style="features")),
            ("B", "Stiftheben", dict(style="penlift")),
            ("C", "Stiftheben + Schleife", dict(style="penlift", refine=True))]


def load(name):
    if name == "astronaut":
        from skimage import data
        return cv2.cvtColor(data.astronaut(), cv2.COLOR_RGB2BGR)
    img = cv2.imread(str(ROOT / "docs" / "auswertung" / "testbilder" / f"{name}.jpg"))
    if img is None:
        raise SystemExit(f"Bild nicht gefunden: {name}")
    return img


def face_models():
    from huggingface_hub import hf_hub_download
    det = cv2.FaceDetectorYN.create(hf_hub_download("opencv/face_detection_yunet", "face_detection_yunet_2023mar.onnx",
                                                    cache_dir=str(MODELS_DIR)), "", (320, 320), 0.6, 0.3, 20)
    rec = cv2.FaceRecognizerSF.create(hf_hub_download("opencv/face_recognition_sface", "face_recognition_sface_2021dec.onnx",
                                                      cache_dir=str(MODELS_DIR)), "")
    return det, rec


def sface(rec, img, row):
    return rec.feature(rec.alignCrop(img, row)).flatten()


def cos(a, b):
    return float(np.dot(a, b) / (np.linalg.norm(a) * np.linalg.norm(b) + 1e-9))


def label(img, text):
    out = img.copy()
    cv2.rectangle(out, (0, 0), (out.shape[1], 64), (255, 255, 255), -1)
    cv2.putText(out, text, (16, 48), cv2.FONT_HERSHEY_SIMPLEX, 1.6, (40, 40, 40), 3, cv2.LINE_AA)
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--bilder", nargs="*", default=DEFAULT_IMAGES)
    ap.add_argument("--sekunden", type=float, default=20.0, help="Rechenzeit-Limit der Schleife je Porträt")
    ap.add_argument("--iter", type=int, default=4000, help="Versuche der Schleife je Porträt (höchstens)")
    a = ap.parse_args()
    det, rec = face_models()
    base = dict(counts=(POINTS,), pen_mm=PEN_MM, width_mm=WIDTH_MM, height_mm=HEIGHT_MM, seed=SEED,
                refine_seconds=a.sekunden, refine_iters=a.iter)
    # Modelle einmal laden, damit die Rechenzeiten vergleichbar sind
    oneline.make(load(a.bilder[0]), DEV, **dict(base, style="penlift"))

    captured = {}
    real_refine = refine.refine

    def capture(strokes, kinds, target, scale, **kw):
        captured["target"] = target
        out = real_refine(strokes, kinds, target, scale, **kw)
        captured["report"] = out[2]
        return out
    refine.refine = capture

    rows = []
    for name in a.bilder:
        img = load(name)
        res = {}
        for key, title, kw in VARIANTS:
            t0 = time.perf_counter()
            r = oneline.make(img, DEV, **dict(base, **kw))
            res[key] = (r, time.perf_counter() - t0)
        rB = res["B"][0]
        W, H = rB["w"], rB["h"]
        assert all(res[k][0]["w"] == W and res[k][0]["h"] == H for k in res), "Zuschnitt unterschiedlich"
        pen_px = rB["variants"][0]["pen_px"]
        polys_B = [np.asarray(p, np.float64) for p in rB["variants"][0]["polys"]]
        target = refine.calibrate(captured["target"], polys_B)      # alle drei gegen dieselbe Vorlage
        photo = vision.decode_image(rB["photo"])
        det.setInputSize((photo.shape[1], photo.shape[0]))
        _, faces = det.detect(photo)
        row = faces[np.argmax(faces[:, 2] * faces[:, 3])] if faces is not None else None
        f_photo = sface(rec, photo, row) if row is not None else None
        panels = [label(cv2.resize(photo, (W * 2, H * 2), interpolation=cv2.INTER_CUBIC), "Vorlage")]
        for key, title, kw in VARIANTS:
            r, dt = res[key]
            v = r["variants"][0]
            polys = [np.asarray(p, np.float64) for p in v["polys"]]
            st = plotplan.plan(polys, W, H, pen_lift=v["pen_lift"])
            ev, ev_feat = refine.evaluate(polys, target), refine.evaluate(polys, target, target["feat"])
            draw1 = oneline.render_strokes(polys, W, H, 1, pen_px)
            sim = cos(f_photo, sface(rec, draw1, row)) if row is not None else float("nan")
            rows.append({"bild": name, "variante": key, "strecke_m": round(st["draw_mm"] / 1000, 2),
                         "leerfahrt_m": round(st["travel_mm"] / 1000, 2), "hebungen": st["lifts"],
                         "plotzeit_min": round(st["minutes"], 2), "rechenzeit_s": round(dt, 1),
                         "fehler_gesamt": round(ev["total"], 5), "fehler_augen_mund": round(ev_feat["total"], 5),
                         "ton": round(ev["tone"], 5), "zu_dunkel": round(ev["dark"], 5), "ueberlappung": round(ev["merge"], 5),
                         "sface": round(sim, 3)})
            panels.append(label(oneline.render_strokes(polys, W, H, 2, pen_px), f"{key}: {title}"))
            print(rows[-1], flush=True)
        rep = captured["report"]
        print(f"  Schleife: {rep['iterations']} Versuche in {rep['seconds']} s, Striche {rep['strokes_before']} -> "
              f"{rep['strokes_after']}, angenommen: " + ", ".join(f"{k} {v['accepted']}" for k, v in rep["moves"].items()))
        sheet = np.hstack([np.pad(p, ((0, 0), (0, 6), (0, 0)), constant_values=200) for p in panels])
        sheet = cv2.resize(sheet, None, fx=0.5, fy=0.5, interpolation=cv2.INTER_AREA)
        cv2.imwrite(str(HERE / f"vergleich_{name}.png"), sheet, [cv2.IMWRITE_PNG_COMPRESSION, 9])

    keys = list(rows[0].keys())
    with open(HERE / "messwerte.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, keys)
        w.writeheader()
        w.writerows(rows)
    write_table(rows, a)


def write_table(rows, a):
    cols = [("strecke_m", "Strecke (m)", 2), ("leerfahrt_m", "Leerfahrt (m)", 2), ("hebungen", "Hebungen", 0),
            ("plotzeit_min", "Plotzeit (min)", 1), ("rechenzeit_s", "Rechenzeit CPU (s)", 1),
            ("fehler_gesamt", "Fehler gesamt", 4), ("fehler_augen_mund", "Fehler Augen/Mund", 4),
            ("ueberlappung", "davon Überlappung", 4), ("sface", "SFace-Ähnlichkeit", 3)]
    lines = ["# Vergleich A / B / C", "",
             f"Postkarte (Standard der App: {WIDTH_MM:.0f} × {HEIGHT_MM:.0f} mm Zeichenfläche), Stift {PEN_MM} mm, "
             f"{POINTS} Punkte, Seed {SEED}, CPU. Schleife: höchstens {a.iter} Versuche bzw. {a.sekunden:.0f} s, "
             "Plotzeit-Limit = Plotzeit des Entwurfs B.", "",
             "Fehler: kleiner = besser (Tonwert auf 3/6 Stiftbreiten + zu dunkel + Überlappung, gewichtet nach Gesichtszonen). "
             "SFace: Ähnlichkeit Zeichnung ↔ Foto laut Gesichtserkennung, größer = besser, unabhängig von der Schleife.", "",
             "## Mittelwerte", "",
             "| Variante | " + " | ".join(c[1] for c in cols) + " |", "|---|" + "---|" * len(cols)]
    for key, title, _ in VARIANTS:
        sel = [r for r in rows if r["variante"] == key]
        vals = [f"{np.mean([r[c] for r in sel]):.{d}f}" for c, _, d in cols]
        lines.append(f"| {key} {title} | " + " | ".join(vals) + " |")
    lines += ["", "## Je Bild", "", "| Bild | Variante | " + " | ".join(c[1] for c in cols) + " |",
              "|---|---|" + "---|" * len(cols)]
    for r in rows:
        lines.append(f"| {r['bild']} | {r['variante']} | " + " | ".join(f"{r[c]:.{d}f}" for c, _, d in cols) + " |")
    lines += ["", "Bilder: `vergleich_<bild>.png` (Vorlage | A | B | C in echter Stiftbreite). Rohdaten: `messwerte.csv`."]
    (HERE / "ERGEBNISSE.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
