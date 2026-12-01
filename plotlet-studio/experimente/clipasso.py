"""Experiment (nicht Teil der App): CLIPasso für Porträts auf dem Stiftplotter.

Nachbau des Verfahrens aus Vinker et al., „CLIPasso: Semantically-Aware Object Sketching“ (SIGGRAPH 2022)
nach dem Paper, ohne den Original-Code (Lizenz CC BY-NC-SA) und ohne diffvg: Die Bézier-Striche zeichnet
der vorhandene PyTorch-Rasterizer aus ki/clipdraw.py (nur importiert, nicht verändert).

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
import torch.nn.functional as F
import torchvision.transforms as T

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(ROOT / "ki"))
sys.path.insert(0, str(ROOT / "vergleich"))
import clipdraw  # noqa: E402
import oneline  # noqa: E402
import plotplan  # noqa: E402
import refine  # noqa: E402
import vergleich  # noqa: E402
import vision  # noqa: E402
from paths import MODELS_DIR  # noqa: E402

SIZE = 224
MEAN = torch.tensor(clipdraw.OPENAI_MEAN)[:, None, None]
STD = torch.tensor(clipdraw.OPENAI_STD)[:, None, None]


def load_rn101(device):
    import open_clip
    model, _, _ = open_clip.create_model_and_transforms("RN101", pretrained="openai", device=device, cache_dir=str(MODELS_DIR))
    model.eval()
    for p in model.parameters():
        p.requires_grad_(False)
    return model.visual


def clip_feats(v, x):
    """x [B, 3, 224, 224] in 0..1 -> (Zwischenschichten 2 und 3, Bildmerkmal)."""
    x = (x - MEAN.to(x.device)) / STD.to(x.device)
    x = v.stem(x)
    l1 = v.layer1(x)
    l2 = v.layer2(l1)
    l3 = v.layer3(l2)
    return [l2, l3], v.attnpool(v.layer4(l3))


def xdog(gray, sigma=0.8, k=1.6, gamma=0.98, eps=-0.1, phi=200):
    g = gray.astype(np.float32) / 255
    d = cv2.GaussianBlur(g, (0, 0), sigma) - gamma * cv2.GaussianBlur(g, (0, 0), sigma * k)
    e = np.where(d >= eps, 1.0, 1 + np.tanh(phi * (d - eps)))
    return 1 - np.clip(e, 0, 1)                                         # 1 = Kante


def saliency(v, img, device):
    """Wo das CLIP-Bildmerkmal empfindlich ist (Gradient), mal Kanten -> Wahrscheinlichkeit für Startpunkte."""
    x = img.clone().requires_grad_(True)
    _, fc = clip_feats(v, x)
    fc.norm().backward()
    g = x.grad.abs().sum(1)[0].cpu().numpy()
    g = cv2.GaussianBlur(g, (0, 0), 4)
    gray = (img[0].mean(0).cpu().numpy() * 255).astype(np.uint8)
    s = g / (g.max() + 1e-9) * (0.2 + xdog(gray))
    s[img[0].mean(0).cpu().numpy() > 0.97] = 0                        # nicht auf leeren Hintergrund
    return s / s.sum()


def init_strokes(sal, n, rng):
    idx = rng.choice(sal.size, size=n, replace=False, p=sal.ravel())
    ys, xs = np.divmod(idx, SIZE)
    p0 = np.stack([xs, ys], 1).astype(np.float32) + 0.5
    pts = [p0]
    for _ in range(3):                                                   # wie im Paper: kleine Zufallsschritte
        pts.append(pts[-1] + rng.uniform(-0.05, 0.05, (n, 2)).astype(np.float32) * SIZE)
    return np.stack(pts, 1)                                              # [n, 4, 2]


def clipasso(v, img, n_strokes, iters, device, seed=0, width=1.5, n_aug=4):
    rng = np.random.default_rng(seed)
    torch.manual_seed(seed)
    pts = torch.tensor(init_strokes(saliency(v, img, device), n_strokes, rng), device=device, requires_grad=True)
    renderer = clipdraw.Renderer(SIZE, device)
    opt = torch.optim.Adam([pts], lr=1.0)
    aug = T.Compose([T.RandomPerspective(fill=1, p=1.0, distortion_scale=0.5),
                     T.RandomResizedCrop(SIZE, scale=(0.8, 0.8), ratio=(1.0, 1.0), antialias=True)])
    with torch.no_grad():
        img_conv, img_fc = clip_feats(v, img)
    for it in range(iters):
        sketch = renderer.render(pts, width / 2)[None, None].expand(1, 3, SIZE, SIZE)
        both = torch.cat([sketch, img], 0)
        batch = torch.cat([aug(both) for _ in range(n_aug)], 0)          # gleiche Verzerrung für Skizze und Foto
        conv, fc = clip_feats(v, batch)
        sk, ph = slice(0, None, 2), slice(1, None, 2)
        loss = sum(F.mse_loss(c[sk], c[ph].detach()) for c in conv)
        loss = loss + 0.1 * (1 - F.cosine_similarity(fc[sk], fc[ph].detach())).mean()
        opt.zero_grad()
        loss.backward()
        opt.step()
        with torch.no_grad():
            pts.clamp_(0, SIZE)
    return pts.detach()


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
            clipasso(v, p["img"], n, a.cpu_probe, dev)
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
            pts = clipasso(v, p["img"], n, a.iter, dev)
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
