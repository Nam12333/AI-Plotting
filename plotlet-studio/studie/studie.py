"""Studie: Wiedererkennbarkeit von KI-Porträts für den Stiftplotter (Plan und Hypothesen: studie/README.md).

Fortsetzbar: Jede Zeichnung wird sofort in ergebnisse/roh.csv geschrieben; ein neuer Start überspringt Erledigtes.
Darf neben anderer Last laufen (niedrige Prozesspriorität, begrenzter Grafikspeicher). Rechenzeiten werden deshalb
separat mit --benchmark gemessen.

Aufruf (aus plotlet-studio):
    ki\\.venv\\Scripts\\python studie\\studie.py [--vram-gb 5] [--nur 0 1 2]
    ki\\.venv\\Scripts\\python studie\\studie.py --benchmark
    ki\\.venv\\Scripts\\python studie\\studie.py --wiederholen      # Zeilen mit Fehlern erneut rechnen"""
import argparse
import csv
import ctypes
import gzip
import json
import os
import subprocess
import sys
import time
import traceback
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
from paths import MODELS_DIR  # noqa: E402

OUT = HERE / "ergebnisse"
IMG = ROOT / "docs" / "auswertung" / "testbilder"
CARD = dict(pen_mm=0.5, width_mm=1520 / 10.5, height_mm=920 / 10.5)        # Postkarte, Standard der App
N_FACES = 48
SEED_FACES = 12                                                              # D mit 3 Seeds nur für die ersten 12
FIELDS = ["bild", "idx", "variante", "punkte", "seed", "bedingung", "status", "sface", "clipl", "yunet", "yunet_score",
          "nme", "strecke_m", "leerfahrt_m", "hebungen", "plotzeit_min", "fehler", "fehler_am", "ueberlappung", "ton",
          "striche", "schritte", "sekunden"]


# --------------------------------------------------------------------------- Störungen (Webcam-typisch)

def degrade(img, kind, rng):
    if kind == "unschaerfe":
        return cv2.GaussianBlur(img, (0, 0), 3)
    if kind == "dunkel":
        x = img.astype(np.float32) * 0.35 + rng.normal(0, 6, img.shape)
        return np.clip(x, 0, 255).astype(np.uint8)
    if kind == "jpeg":
        return cv2.imdecode(cv2.imencode(".jpg", img, [cv2.IMWRITE_JPEG_QUALITY, 15])[1], cv2.IMREAD_COLOR)
    if kind == "aufloesung":
        h, w = img.shape[:2]
        s = 256 / max(h, w)
        small = cv2.resize(img, (round(w * s), round(h * s)), interpolation=cv2.INTER_AREA)
        return cv2.resize(small, (w, h), interpolation=cv2.INTER_CUBIC)
    if kind == "rauschen":
        return np.clip(img.astype(np.float32) + rng.normal(0, 20, img.shape), 0, 255).astype(np.uint8)
    raise ValueError(kind)


DEGRADATIONS = ["unschaerfe", "dunkel", "jpeg", "aufloesung", "rauschen"]


# --------------------------------------------------------------------------- Messung

class Meter:
    def __init__(self, dev):
        import open_clip
        self.det, self.rec = vergleich.face_models()
        self.dev = dev
        model, _, pre = open_clip.create_model_and_transforms("ViT-L-14-quickgelu", pretrained="openai", device=dev,
                                                             cache_dir=str(MODELS_DIR))
        self.clip = model.eval().half() if dev.type == "cuda" else model.eval()
        self.pre = pre

    def clip_feat(self, bgr):
        from PIL import Image
        x = self.pre(Image.fromarray(cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB)))[None].to(self.dev)
        with torch.no_grad():
            f = self.clip.encode_image(x.half() if self.dev.type == "cuda" else x).float()
        f = f / f.norm(dim=-1, keepdim=True)
        return f[0].cpu().numpy()

    def face_row(self, bgr):
        self.det.setInputSize((bgr.shape[1], bgr.shape[0]))
        _, faces = self.det.detect(bgr)
        return None if faces is None else faces[np.argmax(faces[:, 2] * faces[:, 3])]

    def measure(self, P, polys, pen_lift, row=None):
        """Alle Messgrößen einer Zeichnung. P: Bezug (Foto, Merkmale, Vorlage) derselben Person."""
        W, H = P["W"], P["H"]
        arr = [np.asarray(p, np.float64) for p in polys if len(p) >= 2]
        st = plotplan.plan(arr, W, H, pen_lift=pen_lift)
        draw = oneline.render_strokes(arr, W, H, 1, P["pen_px"])
        row = P["row"] if row is None else row
        fs = vergleich.sface(self.rec, draw, row)
        fc = self.clip_feat(draw)
        m = {"sface": round(vergleich.cos(fs, P["f_photo"]), 5), "clipl": round(float(fc @ P["c_photo"]), 5),
             "strecke_m": round(st["draw_mm"] / 1000, 3), "leerfahrt_m": round(st["travel_mm"] / 1000, 3),
             "hebungen": st["lifts"], "plotzeit_min": round(st["minutes"], 3), "striche": len(arr)}
        # Findet der Gesichtsdetektor in der Zeichnung ein Gesicht an der richtigen Stelle?
        dr = self.face_row(draw)
        m["yunet"], m["yunet_score"], m["nme"] = 0, "", ""
        if dr is not None and _iou(dr[:4], P["row"][:4]) > 0.3:
            lp, ld = P["row"][4:14].reshape(5, 2), dr[4:14].reshape(5, 2)
            m["yunet"], m["yunet_score"] = 1, round(float(dr[14]), 4)
            m["nme"] = round(float(np.linalg.norm(lp - ld, axis=1).mean() / np.linalg.norm(lp[0] - lp[1])), 5)
        if P["tgt"]["T"].shape == (H, W):
            ev, evf = refine.evaluate(arr, P["tgt"]), refine.evaluate(arr, P["tgt"], P["tgt"]["feat"])
            m.update(fehler=round(ev["total"], 6), fehler_am=round(evf["total"], 6), ueberlappung=round(ev["merge"], 6),
                     ton=round(ev["tone"], 6))
        return m, fs, fc


def _iou(a, b):
    ax0, ay0, aw, ah = a
    bx0, by0, bw, bh = b
    ix = max(0, min(ax0 + aw, bx0 + bw) - max(ax0, bx0))
    iy = max(0, min(ay0 + ah, by0 + bh) - max(ay0, by0))
    inter = ix * iy
    return inter / (aw * ah + bw * bh - inter + 1e-9)


# --------------------------------------------------------------------------- Ablauf

class Study:
    def __init__(self, dev, retry):
        self.dev = dev
        OUT.mkdir(parents=True, exist_ok=True)
        (OUT / "merkmale").mkdir(exist_ok=True)
        (OUT / "zeichnungen").mkdir(exist_ok=True)
        self.csv = OUT / "roh.csv"
        self.done = set()
        rows = []
        if self.csv.exists():
            with open(self.csv, encoding="utf-8") as f:
                rows = list(csv.DictReader(f))
            if retry:                                     # fehlerhafte Zeilen entfernen, damit sie neu gerechnet werden
                rows = [r for r in rows if r["status"] == "ok" or r["status"].startswith("kein")]
                with open(self.csv, "w", newline="", encoding="utf-8") as f:
                    w = csv.DictWriter(f, FIELDS)
                    w.writeheader()
                    w.writerows(rows)
            self.done = {self.key(r["idx"], r["variante"], r["punkte"], r["seed"], r["bedingung"]) for r in rows}
        else:
            with open(self.csv, "w", newline="", encoding="utf-8") as f:
                csv.DictWriter(f, FIELDS).writeheader()
        self.meter = Meter(dev)
        self.n_new = 0

    @staticmethod
    def key(idx, var, n, seed, cond):
        return f"{int(idx):02d}_{var}_{n}_{seed}_{cond}"

    def is_done(self, idx, var, n, seed, cond):
        return self.key(idx, var, n, seed, cond) in self.done

    def write(self, idx, var, n, seed, cond, status, m=None, feats=None, polys=None, extra=None):
        k = self.key(idx, var, n, seed, cond)
        row = {f: "" for f in FIELDS}
        row.update(bild=f"person_{idx:02d}", idx=idx, variante=var, punkte=n, seed=seed, bedingung=cond, status=status)
        row.update(m or {})
        row.update(extra or {})
        with open(self.csv, "a", newline="", encoding="utf-8") as f:
            csv.DictWriter(f, FIELDS).writerow(row)
        if feats is not None:
            np.savez_compressed(OUT / "merkmale" / f"{k}.npz", sface=feats[0], clip=feats[1])
        if polys is not None:
            with gzip.open(OUT / "zeichnungen" / f"{k}.json.gz", "wt", encoding="utf-8") as f:
                json.dump([np.round(np.asarray(p), 1).tolist() for p in polys], f)
        self.done.add(k)
        self.n_new += 1
        msg = f"sface={row['sface']}" if status == "ok" else status
        print(f"[{time.strftime('%H:%M:%S')}] {k:<40} {msg}", flush=True)

    # ---- Bezug je Person: Foto, Merkmale, Vorlage, dazu B mit drei Punkte-Budgets
    def prepare(self, idx, img):
        drafts = {}
        real = refine.refine

        def capture(strokes, kinds, target, scale, **kw):
            drafts[len(drafts)] = (strokes, target)
            return strokes, kinds, {"budget_ms": 1e12}
        refine.refine = capture
        try:
            r = oneline.make(img, self.dev, counts=(1200, 2200, 3500), style="penlift", refine=True, seed=0, **CARD)
        finally:
            refine.refine = real
        photo = vision.decode_image(r["photo"])
        row = self.meter.face_row(photo)
        if row is None:
            raise ValueError("kein Gesicht im Foto")
        strokes, target = drafts[1]                                  # Vorlage auf B mit 2200 Punkten abgestimmt
        P = {"W": r["w"], "H": r["h"], "photo": photo, "row": row, "pen_px": r["variants"][0]["pen_px"],
             "tgt": refine.calibrate(target, [np.asarray(q) for q in strokes])}
        P["f_photo"] = vergleich.sface(self.meter.rec, photo, row)
        P["c_photo"] = self.meter.clip_feat(photo)
        np.savez_compressed(OUT / "merkmale" / f"foto_{idx:02d}.npz", sface=P["f_photo"], clip=P["c_photo"])
        return P, r

    def run_job(self, fn, idx, var, n, seed, cond):
        """Ein Rechenschritt mit Wiederholung bei vollem Grafikspeicher (z. B. wenn ein Spiel gerade viel braucht)."""
        for attempt in range(4):
            try:
                return fn()
            except torch.cuda.OutOfMemoryError:
                torch.cuda.empty_cache()
                print(f"  Grafikspeicher voll, warte 30 s (Versuch {attempt + 1}/4)", flush=True)
                time.sleep(30)
            except ValueError as e:                                   # z. B. kein Gesicht im gestörten Bild
                self.write(idx, var, n, seed, cond, "kein Gesicht" if "Gesicht" in str(e) else f"fehler: {e}")
                return None
            except Exception as e:                                    # noqa: BLE001
                traceback.print_exc()
                self.write(idx, var, n, seed, cond, f"fehler: {type(e).__name__}: {e}"[:200])
                return None
        self.write(idx, var, n, seed, cond, "fehler: Grafikspeicher")
        return None

    def jobs_for(self, phase, idx):
        j = []
        if phase == 1:
            j += [("B", n, 0, "sauber") for n in (1200, 2200, 3500)]
            j += [("A", 2200, 0, "sauber"), ("B", 2200, 1, "sauber"), ("B", 2200, 2, "sauber"), ("C", 2200, 0, "sauber")]
            j += [("B", 2200, 0, d) for d in DEGRADATIONS]
        elif phase == 2:
            j += [("D", 2200, 0, "sauber")]
        elif phase == 3:
            j += [("E", 64, 0, "sauber")]
        elif phase == 4 and idx < SEED_FACES:
            j += [("D", 2200, s, "sauber") for s in (1, 2)]
        return [x for x in j if not self.is_done(idx, *x)]

    def run(self, faces):
        for phase in (1, 2, 3, 4):
            print(f"===== Phase {phase} =====", flush=True)
            for idx in faces:
                todo = self.jobs_for(phase, idx)
                if not todo:
                    continue
                img = cv2.imread(str(IMG / f"person_{idx:02d}.jpg"))
                prep = self.run_job(lambda: self.prepare(idx, img), idx, "Bezug", 0, 0, "sauber")
                if prep is None:
                    continue
                P, rB = prep
                for var, n, seed, cond in todo:
                    self.one(P, rB, img, idx, var, n, seed, cond)
                torch.cuda.empty_cache() if self.dev.type == "cuda" else None
        print(f"Fertig: {self.n_new} neue Zeichnungen.", flush=True)

    def one(self, P, rB, img, idx, var, n, seed, cond):
        def compute():
            row = None
            if var == "B" and cond == "sauber" and seed == 0:
                v = rB["variants"][(1200, 2200, 3500).index(n)]
                polys, lift, steps = v["polys"], True, ""
            elif var == "B" and cond == "sauber":
                v = oneline.make(img, self.dev, counts=(n,), style="penlift", seed=seed, **CARD)["variants"][0]
                polys, lift, steps = v["polys"], True, ""
            elif var == "B":                                          # gestörtes Eingangsbild
                rng = np.random.default_rng(1000 + idx)
                r = oneline.make(degrade(img, cond, rng), self.dev, counts=(n,), style="penlift", seed=seed, **CARD)
                row = self.meter.face_row(vision.decode_image(r["photo"]))
                if row is None:
                    raise ValueError("kein Gesicht im gestörten Foto")
                # Eigener Bildausschnitt des gestörten Fotos (kann um Pixel abweichen): dort messen, Bezug bleibt das
                # saubere Foto (SFace/CLIP); Tonwertfehler entfällt, weil die Vorlage zum sauberen Ausschnitt gehört
                v = r["variants"][0]
                Pd = dict(P, W=r["w"], H=r["h"], row=row, pen_px=v["pen_px"], tgt={"T": np.zeros((1, 1))})
                m, fs, fc = self.meter.measure(Pd, v["polys"], True, row)
                return m, (fs, fc), v["polys"], ""
            elif var == "A":
                v = oneline.make(img, self.dev, counts=(n,), style="features", seed=seed, **CARD)["variants"][0]
                polys, lift, steps = v["polys"], False, ""
            elif var == "C":
                v = oneline.make(img, self.dev, counts=(n,), style="penlift", refine=True, refine_iters=3000,
                                 refine_seconds=1e9, seed=seed, **CARD)["variants"][0]
                polys, lift, steps = v["polys"], True, v["refine"]["iterations"]
            elif var in ("D", "E"):
                r = clipasso.make(img, self.dev, start="draft" if var == "D" else "saliency", seed=seed,
                                  strokes=64, iters=2000, **CARD)
                if (r["w"], r["h"]) != (P["W"], P["H"]):
                    raise ValueError(f"fehler: anderer Zuschnitt {r['w']}x{r['h']}")
                v = r["variants"][0]
                polys, lift, steps = v["polys"], True, v["steps"]
            m, fs, fc = self.meter.measure(P, polys, lift, row)
            return m, (fs, fc), polys, steps
        res = self.run_job(compute, idx, var, n, seed, cond)
        if res is None:
            return
        m, feats, polys, steps = res
        self.write(idx, var, n, seed, cond, "ok", m, feats, polys, {"schritte": steps})


# --------------------------------------------------------------------------- Rechenzeit ohne Last

def benchmark(dev):
    """Rechenzeit je Verfahren auf 5 Gesichtern; nur laufen lassen, wenn der Rechner sonst nichts tut."""
    rows = []
    kw = dict(counts=(2200,), seed=0, **CARD)
    cases = [("A", lambda im, d: oneline.make(im, d, style="features", **kw)),
             ("B", lambda im, d: oneline.make(im, d, style="penlift", **kw)),
             ("C", lambda im, d: oneline.make(im, d, style="penlift", refine=True, refine_iters=3000, refine_seconds=1e9, **kw)),
             ("D", lambda im, d: clipasso.make(im, d, start="draft", seed=0, iters=2000, **CARD)),
             ("E", lambda im, d: clipasso.make(im, d, seed=0, iters=2000, **CARD))]
    if dev.type == "cpu":                                                 # eigener Prozess, siehe main()
        cases = [("B (CPU)", lambda im, d: oneline.make(im, d, style="penlift", **kw))]
    for idx in range(5):
        img = cv2.imread(str(IMG / f"person_{idx:02d}.jpg"))
        if idx == 0:                                                  # Modelle laden, nicht mitmessen
            cases[0][1](img, dev)
            if len(cases) > 1:
                cases[1][1](img, dev)
        for name, fn in cases:
            if dev.type == "cuda":
                torch.cuda.synchronize()
            t = time.perf_counter()
            fn(img, dev)
            if dev.type == "cuda":
                torch.cuda.synchronize()
            rows.append({"idx": idx, "variante": name, "sekunden": round(time.perf_counter() - t, 2)})
            print(rows[-1], flush=True)
    if dev.type == "cpu":
        return rows
    # Die Modelle bleiben nach dem ersten Laden auf ihrem Gerät. Die CPU-Reserve wird deshalb in einem
    # eigenen Prozess ohne sichtbare Grafikkarte gemessen.
    env = dict(os.environ, CUDA_VISIBLE_DEVICES="")
    subprocess.run([sys.executable, "-u", __file__, "--benchmark", "--cpu-teil"], env=env, check=True)
    with open(OUT / "rechenzeit_cpu.csv", encoding="utf-8") as f:
        rows += [dict(r, idx=int(r["idx"]), sekunden=float(r["sekunden"])) for r in csv.DictReader(f)]
    with open(OUT / "rechenzeit.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, ["idx", "variante", "sekunden"])
        w.writeheader()
        w.writerows(rows)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--vram-gb", type=float, default=5.0, help="höchstens so viel Grafikspeicher belegen")
    ap.add_argument("--nur", type=int, nargs="*", help="nur diese Gesichter (Index 0–47)")
    ap.add_argument("--benchmark", action="store_true")
    ap.add_argument("--cpu-teil", action="store_true", help=argparse.SUPPRESS)
    ap.add_argument("--wiederholen", action="store_true", help="Zeilen mit Fehlern neu rechnen")
    ap.add_argument("--normale-prioritaet", action="store_true")
    a = ap.parse_args()
    dev = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    if not a.normale_prioritaet and not a.benchmark and sys.platform == "win32":
        k32 = ctypes.windll.kernel32
        k32.SetPriorityClass(k32.GetCurrentProcess(), 0x00004000)    # unter normal: Spiele und Bedienung haben Vorrang
    if dev.type == "cuda" and not a.benchmark:
        total = torch.cuda.get_device_properties(0).total_memory / 2 ** 30
        torch.cuda.set_per_process_memory_fraction(min(1.0, a.vram_gb / total))
    OUT.mkdir(parents=True, exist_ok=True)
    if a.benchmark and a.cpu_teil:
        rows = benchmark(torch.device("cpu"))
        with open(OUT / "rechenzeit_cpu.csv", "w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, ["idx", "variante", "sekunden"])
            w.writeheader()
            w.writerows(rows)
        return
    if a.benchmark:
        benchmark(dev)
        return
    Study(dev, a.wiederholen).run(a.nur if a.nur else list(range(N_FACES)))


if __name__ == "__main__":
    main()
