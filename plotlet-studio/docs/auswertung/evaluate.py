"""Auswertung des Eine-Linie-Porträts (Wiedererkennbarkeit, Ablationsstudie, Plotzeit).

Aufruf (aus dem Ordner plotlet-studio):
    ki\\.venv\\Scripts\\python docs\\auswertung\\evaluate.py

Testpersonen: 16 KI-generierte Gesichter (Stable Diffusion Turbo, feste Seeds -> reproduzierbar, keine echten Personen).

Wiedererkennbarkeit: Das Gesichtserkennungsnetz SFace (OpenCV) berechnet für Foto und Zeichnung je einen
Merkmalsvektor. Gemessen werden
  * Ähnlichkeit (Kosinus) zwischen Zeichnung und Foto derselben Person,
  * Abstand zur ähnlichsten FREMDEN Person (Marge > 0 = eigene Person ist ähnlicher als alle anderen),
  * Identifikationsrate: Anteil der Zeichnungen, deren ähnlichstes Foto das richtige ist (Zufall = 1/16).
Zeichnung und Foto sind deckungsgleich (gleicher Bildausschnitt), daher werden für beide dieselben
Gesichtspunkte zur Ausrichtung verwendet – die Zeichnung muss das Gesicht nicht selbst „finden“.

Ablation (Bausteine schrittweise hinzugefügt):
  A  Punkte-Labyrinth (klassische TSP-Art: Stippling + Rundreise)
  B  + Gesichts-Segmentierung und Konturen als Striche (Schattierung als Punkte-Kritzel)
  C  + Flow-Field-Schraffur (Haare/Schatten entlang der Bildstruktur)
  D  + Sprünge über vorhandene Linien geführt (Dijkstra)  = aktuelles Verfahren
"""
import csv
import math
import sys
import time
from pathlib import Path

import cv2
import numpy as np
import torch

HERE = Path(__file__).resolve().parent
KI = HERE.parent.parent / "ki"
sys.path.insert(0, str(KI))
import oneline  # noqa: E402
from paths import MODELS_DIR  # noqa: E402

DEV = torch.device("cuda" if torch.cuda.is_available() else "cpu")
PEN_MM, HEIGHT_MM, POINTS = 0.5, 87.0, 2200
STEPS_PER_MM, MS_PER_STEP, MS_PER_CMD = 10.5, 12.5, 10.0       # Plotlet-Kennwerte (wie in der App)
REF = 768                                                      # Vergleichsauflösung (lange Seite)
IMG_DIR = HERE / "testbilder"

PEOPLE = [
    "young woman with long straight black hair, east asian",
    "middle aged man with full beard and glasses",
    "teenage girl with blond ponytail and freckles",
    "elderly man with bald head and white mustache",
    "young black man with short curly hair",
    "woman in her forties with red bob haircut",
    "young man with long wavy brown hair and stubble",
    "older woman with grey curly hair and round glasses",
    "south asian man with short black hair and thick eyebrows",
    "young woman with afro hair, smiling",
    "man with shaved head and goatee",
    "girl with dark braids and a headband",
    "middle aged woman with short blond pixie cut",
    "young latino man with slicked back hair",
    "elderly woman with white hair in a bun",
    "young man with messy black hair and bangs, laughing",
]
# 32 weitere Personen aus festen Kombinationen (Alter × Person × Merkmal) -> insgesamt 48
_AGE = ["young", "middle aged", "elderly", "teenage"]
_WHO = ["man", "woman", "man", "woman"]
_ORIGIN = ["european", "african", "east asian", "south asian", "latino", "middle eastern", "", ""]
_EXTRA = ["with glasses", "with short hair", "with long hair", "with a beard", "with curly hair", "with a cap",
          "with a ponytail", "with dyed blue hair"]
for _i in range(32):
    _w = _WHO[_i % 4]
    _x = _EXTRA[(_i * 3) % 8]
    if _w == "woman" and "beard" in _x:
        _x = "with earrings"
    PEOPLE.append(f"{_AGE[(_i // 4) % 4]} {_ORIGIN[_i % 8]} {_w} {_x}".replace("  ", " "))
LIGHT = ["soft window light", "dim room light", "bright office light", "warm lamp light"]

CONFIGS = [
    ("A", "Punkte-Labyrinth (klassisch)", dict(style="classic")),
    ("B", "+ Segmentierung & Konturen", dict(style="features", hatch=False, route=False)),
    ("C", "+ Flow-Field-Schraffur", dict(style="features", hatch=True, route=False)),
    ("D", "+ Sprung-Routing (aktuell)", dict(style="features", hatch=True, route=True)),
]


def make_testset():
    IMG_DIR.mkdir(parents=True, exist_ok=True)
    missing = [i for i in range(len(PEOPLE)) if not (IMG_DIR / f"person_{i:02d}.jpg").exists()]
    if not missing:
        return
    import txt2img
    pipe = txt2img._load(DEV)
    for i in missing:
        prompt = f"webcam selfie photo of a {PEOPLE[i]}, looking at camera, {LIGHT[i % 4]}, indoor background"
        g = torch.Generator(DEV.type).manual_seed(1000 + i)
        im = pipe(prompt=prompt, negative_prompt="drawing, illustration, cartoon, blurry, deformed",
                  num_inference_steps=4, guidance_scale=1.5, height=512, width=512, generator=g).images[0]
        a = cv2.resize(np.asarray(im)[:, :, ::-1], (1024, 1024), interpolation=cv2.INTER_CUBIC)
        cv2.imwrite(str(IMG_DIR / f"person_{i:02d}.jpg"), a, [cv2.IMWRITE_JPEG_QUALITY, 92])
        print("Testbild", i, "erzeugt")


def face_models():
    from huggingface_hub import hf_hub_download
    det = cv2.FaceDetectorYN.create(hf_hub_download("opencv/face_detection_yunet", "face_detection_yunet_2023mar.onnx",
                                                    cache_dir=str(MODELS_DIR)), "", (320, 320), 0.6, 0.3, 20)
    rec = cv2.FaceRecognizerSF.create(hf_hub_download("opencv/face_recognition_sface", "face_recognition_sface_2021dec.onnx",
                                                      cache_dir=str(MODELS_DIR)), "")
    return det, rec


def feature(rec, img, row):
    aligned = rec.alignCrop(img, row)
    return rec.feature(aligned).flatten()


def cos(a, b):
    return float(np.dot(a, b) / (np.linalg.norm(a) * np.linalg.norm(b) + 1e-9))


def main():
    make_testset()
    det, rec = face_models()
    files = sorted(IMG_DIR.glob("person_*.jpg"))
    photos, rows, drawings, stats = [], [], {c[0]: [] for c in CONFIGS}, []
    examples = []
    for pi, f in enumerate(files):
        img = cv2.imread(str(f))
        crop, _ = oneline.portrait_crop(img)
        s = REF / max(crop.shape[:2])
        ref = cv2.resize(crop, (round(crop.shape[1] * s), round(crop.shape[0] * s)), interpolation=cv2.INTER_AREA)
        det.setInputSize((ref.shape[1], ref.shape[0]))
        _, faces = det.detect(ref)
        if faces is None:
            print("kein Gesicht:", f.name); continue
        row = faces[np.argmax(faces[:, 2] * faces[:, 3])]
        photos.append(feature(rec, ref, row)); rows.append(row)
        ex = [ref]
        for key, name, kw in CONFIGS:
            t0 = time.time()
            r = oneline.make(img, DEV, counts=(POINTS,), pen_mm=PEN_MM, height_mm=HEIGHT_MM, **kw)
            dt = time.time() - t0
            v = r["variants"][0]
            path = np.asarray(v["polys"][0], np.float64)
            k = ref.shape[1] / r["w"]                         # gleiche Lage wie das Foto, nur andere Auflösung
            pen_ref = PEN_MM / (HEIGHT_MM / ref.shape[0])
            draw = oneline.render_preview(path * k, ref.shape[1], ref.shape[0], scale=1, width=pen_ref)
            drawings[key].append(feature(rec, draw, row))
            ex.append(draw)
            mm_per_px = HEIGHT_MM / r["h"]
            e = np.linalg.norm(np.diff(path, axis=0), axis=1)
            pen_px = PEN_MM / mm_per_px
            jumps = e[e > 6 * pen_px]
            length_mm = float(e.sum()) * mm_per_px
            plot_min = (length_mm * STEPS_PER_MM * MS_PER_STEP + len(path) * MS_PER_CMD) / 60000
            stats.append(dict(person=pi, config=key, length_mm=round(length_mm), plot_min=round(plot_min, 2),
                              jumps=len(jumps), jump_mm=round(float(jumps.sum()) * mm_per_px, 1), seconds=round(dt, 2)))
        examples.append(ex)
        print(f"Person {pi:02d} fertig")

    P = np.array(photos)
    n = len(P)
    impostor = [cos(P[i], P[j]) for i in range(n) for j in range(n) if i != j]
    rng = np.random.default_rng(0)
    boot = rng.integers(0, n, size=(2000, n))           # Bootstrap-Stichproben (Personen mit Zurücklegen)

    def ci(values):
        v = np.asarray(values, np.float64)
        means = v[boot].mean(1)
        return float(np.percentile(means, 2.5)), float(np.percentile(means, 97.5))

    per_cfg = {}
    results = []
    for key, name, _ in CONFIGS:
        D = np.array(drawings[key])
        S = np.array([[cos(D[i], P[j]) for j in range(n)] for i in range(n)])
        own = np.diag(S)
        other = np.where(np.eye(n, dtype=bool), -np.inf, S).max(1)
        ranks = [(S[i] > S[i, i]).sum() + 1 for i in range(n)]
        st = [x for x in stats if x["config"] == key]
        hit = np.array([r == 1 for r in ranks], np.float64)
        per_cfg[key] = dict(sim=own, margin=own - other, hit=hit,
                            jumps=np.array([x["jumps"] for x in st], np.float64))
        results.append(dict(
            key=key, name=name, n=n,
            top1=float(np.mean([r == 1 for r in ranks])), top3=float(np.mean([r <= 3 for r in ranks])),
            mean_rank=float(np.mean(ranks)), sim=float(own.mean()), margin=float((own - other).mean()),
            length_mm=float(np.mean([x["length_mm"] for x in st])), plot_min=float(np.mean([x["plot_min"] for x in st])),
            jumps=float(np.mean([x["jumps"] for x in st])), jump_mm=float(np.mean([x["jump_mm"] for x in st])),
            seconds=float(np.mean([x["seconds"] for x in st])),
            top1_ci=ci(hit), sim_ci=ci(own), margin_ci=ci(own - other), jumps_ci=ci(per_cfg[key]["jumps"])))
    # Gepaarte Vergleiche: jeder Schritt gegenüber dem vorherigen (gleiche Personen)
    paired = []
    keys = [c[0] for c in CONFIGS]
    for a, b in zip(keys[:-1], keys[1:]):
        for metric in ("sim", "margin", "jumps"):
            dlt = per_cfg[b][metric] - per_cfg[a][metric]
            lo, hi = ci(dlt)
            paired.append(dict(step=f"{a} → {b}", metric=metric, delta=float(dlt.mean()), lo=lo, hi=hi,
                               sig=not (lo <= 0 <= hi)))

    # Dateien schreiben
    with open(HERE / "messwerte_pro_bild.csv", "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=list(stats[0].keys())); w.writeheader(); w.writerows(stats)
    with open(HERE / "ergebnisse.csv", "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=list(results[0].keys())); w.writeheader(); w.writerows(results)
    write_report(results, n, float(np.mean(impostor)), paired)
    write_figures(results, examples)
    for r in results:
        print(f"{r['key']} {r['name']:32s} Top-1 {r['top1']*100:5.1f} %  Rang Ø {r['mean_rank']:4.1f}  Ähnl. {r['sim']:.3f}  "
              f"Marge {r['margin']:+.3f}  Linie {r['length_mm']/1000:.2f} m  Plot {r['plot_min']:.1f} min  Sprünge {r['jumps']:.1f}")


def write_figures(results, examples):
    from PIL import Image, ImageDraw, ImageFont
    font = ImageFont.truetype(r"C:\Windows\Fonts\segoeuib.ttf", 22) if Path(r"C:\Windows\Fonts\segoeuib.ttf").exists() else None
    # Beispiele: Foto + A–D für 6 Personen
    tw, th = 240, 300
    pick = examples[:6]
    sheet = Image.new("RGB", (5 * (tw + 10) + 10, 40 + len(pick) * (th + 10)), (236, 239, 244))
    d = ImageDraw.Draw(sheet)
    for c, name in enumerate(["Foto", "A", "B", "C", "D"]):
        d.text((10 + c * (tw + 10) + tw // 2, 22), name, fill=(29, 36, 51), font=font, anchor="mm")
    for r, ex in enumerate(pick):
        for c, im in enumerate(ex):
            t = cv2.resize(im, (tw, th), interpolation=cv2.INTER_AREA)
            sheet.paste(Image.fromarray(cv2.cvtColor(t, cv2.COLOR_BGR2RGB)), (10 + c * (tw + 10), 40 + r * (th + 10)))
    sheet.save(HERE / "beispiele.png")
    # Balkendiagramm: Identifikationsrate und Marge
    W, H = 900, 420
    img = Image.new("RGB", (W, H), (255, 255, 255))
    d = ImageDraw.Draw(img)
    small = ImageFont.truetype(r"C:\Windows\Fonts\segoeui.ttf", 17) if font else None
    d.text((20, 14), "Identifikationsrate (Top-1) je Verfahren – Zufall wäre %.0f %%" % (100 / results[0]["n"]), fill=(29, 36, 51), font=font)
    base, top = H - 60, 70
    bw = 120
    for i, r in enumerate(results):
        x = 80 + i * 200
        hgt = (base - top) * r["top1"]
        d.rectangle([x, base - hgt, x + bw, base], fill=(47, 107, 255) if r["key"] == "D" else (160, 176, 210))
        d.text((x + bw / 2, base - hgt - 16), f"{r['top1']*100:.0f} %", fill=(29, 36, 51), font=font, anchor="mm")
        d.text((x + bw / 2, base + 22), r["key"], fill=(29, 36, 51), font=font, anchor="mm")
    chance = base - (base - top) / results[0]["n"]
    d.line([60, chance, W - 40, chance], fill=(224, 72, 62), width=2)
    d.text((W - 40, chance - 14), "Zufall", fill=(224, 72, 62), font=small, anchor="rm")
    img.save(HERE / "identifikation.png")


def write_report(results, n, impostor, paired):
    lines = [
        "# Auswertung: Eine-Linie-Porträt",
        "",
        f"Testmenge: {n} KI-generierte Gesichter (unterschiedliches Alter, Geschlecht, Herkunft, Frisur, Licht). "
        f"Je Bild {POINTS} Punkte-Budget, Stift {PEN_MM} mm, Porträthöhe {HEIGHT_MM:.0f} mm (Postkarte).",
        "",
        "Wiedererkennbarkeit gemessen mit dem Gesichtserkennungsnetz SFace: Ähnlichkeit der Zeichnung zum Foto derselben "
        "Person, Marge zur ähnlichsten fremden Person, und Identifikationsrate (ist das ähnlichste der "
        f"{n} Fotos das richtige? Zufall = {100 / n:.1f} %).",
        "",
        "Werte in Klammern: 95-%-Konfidenzintervall (Bootstrap über die Testpersonen, 2000 Wiederholungen).",
        "",
        "| | Verfahren | Top-1 | Top-3 | Ähnlichkeit | Marge | Linienlänge | Plotzeit | Sprünge |",
        "|---|---|---|---|---|---|---|---|---|",
    ]
    for r in results:
        lines.append(f"| {r['key']} | {r['name']} | {r['top1']*100:.0f} % ({r['top1_ci'][0]*100:.0f}–{r['top1_ci'][1]*100:.0f}) | "
                     f"{r['top3']*100:.0f} % | {r['sim']:.3f} ({r['sim_ci'][0]:.3f}–{r['sim_ci'][1]:.3f}) | "
                     f"{r['margin']:+.3f} ({r['margin_ci'][0]:+.3f}–{r['margin_ci'][1]:+.3f}) | {r['length_mm']/1000:.2f} m | "
                     f"{r['plot_min']:.1f} min | {r['jumps']:.1f} ({r['jumps_ci'][0]:.1f}–{r['jumps_ci'][1]:.1f}) |")
    names = {"sim": "Ähnlichkeit", "margin": "Marge", "jumps": "Sprünge"}
    lines += ["", "**Gepaarte Vergleiche** (gleiche Personen, Differenz des nachfolgenden zum vorherigen Verfahren):", "",
              "| Schritt | Messgröße | Differenz | 95-%-KI | signifikant |", "|---|---|---|---|---|"]
    for p in paired:
        f = "+.1f" if p["metric"] == "jumps" else "+.3f"
        lines.append(f"| {p['step']} | {names[p['metric']]} | {format(p['delta'], f)} | {format(p['lo'], f)} … {format(p['hi'], f)} | "
                     f"{'ja' if p['sig'] else 'nein'} |")
    lines += [
        "",
        f"Zum Vergleich: Ähnlichkeit zwischen Fotos *verschiedener* Personen im Mittel {impostor:.3f}.",
        "",
        "* **Sprünge:** gerade Verbindungsstücke länger als 6 Stiftbreiten (sichtbare Linien, die nicht zum Motiv gehören).",
        "* **Plotzeit:** geschätzt aus Linienlänge und Befehlszahl mit den Kennwerten des Plotlet (12,5 ms je Schritt, 10,5 Schritte/mm, 10 ms je Befehl).",
        "* **Rechenzeit:** pro Porträt auf der verwendeten Grafikkarte, einschließlich Laden der Modelle beim ersten Bild.",
        "",
        "![Identifikationsrate](identifikation.png)",
        "",
        "![Beispiele: Foto und Verfahren A–D](beispiele.png)",
        "",
        "Rohdaten: `ergebnisse.csv`, `messwerte_pro_bild.csv`. Reproduzieren: `ki\\.venv\\Scripts\\python docs\\auswertung\\evaluate.py`.",
    ]
    (HERE / "AUSWERTUNG.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
