"""CLIPasso-Skizze als Porträt-Stil (braucht eine NVIDIA-Grafikkarte).

Nachbau des Verfahrens aus Vinker et al., „CLIPasso: Semantically-Aware Object Sketching“ (SIGGRAPH 2022)
nach dem Paper, ohne den Original-Code (Lizenz CC BY-NC-SA) und ohne diffvg: Die Bézier-Striche zeichnet
der PyTorch-Rasterizer aus clipdraw.py.

  * Striche: kubische Bézier-Kurven (4 Kontrollpunkte), schwarz auf weiß, in echter Stiftbreite
  * Start: Punkte aus einer Salienzkarte. Abweichung vom Paper: statt der Relevanzkarte des ViT-B/32
    (Chefer et al.) der Gradient des CLIP-Bildmerkmals nach dem Bild, geglättet, mal einer XDoG-Kantenkarte
  * Hintergrund weiß (Personen-Segmentierung aus oneline statt U2-Net)
  * Verlust: L2 auf den Zwischenschichten 2 und 3 von CLIP RN101 (Form) + 0,1 × (1 − Kosinus) der
    CLIP-Bildmerkmale (Inhalt), je über 4 gemeinsame Augmentierungen (Perspektive, Ausschnitt)
  * Adam, Lernrate 1,0

Messung (experimente/CLIPASSO.md): lockere Skizzen, aber schlechter wiedererkennbar als das Porträt mit
Stiftheben; etwa 2,5–3,3 min je Skizze auf einer RTX 4070 Ti, auf der CPU Stunden."""
import threading
import time

import cv2
import numpy as np
import torch
import torch.nn.functional as F
import torchvision.transforms as T

import clipdraw
import oneline
import vision
from paths import MODELS_DIR

SIZE = 224
MEAN = torch.tensor(clipdraw.OPENAI_MEAN)[:, None, None]
STD = torch.tensor(clipdraw.OPENAI_STD)[:, None, None]

_rn101 = {}
_lock = threading.Lock()


def load_rn101(device):
    with _lock:
        if device.type not in _rn101:
            import open_clip
            model, _, _ = open_clip.create_model_and_transforms("RN101", pretrained="openai", device=device,
                                                                cache_dir=str(MODELS_DIR))
            model.eval()
            for p in model.parameters():
                p.requires_grad_(False)
            _rn101[device.type] = model.visual
        return _rn101[device.type]


def clip_feats(v, x):
    """x [B, 3, 224, 224] in 0..1 -> (Zwischenschichten 2 und 3, Bildmerkmal)."""
    x = (x - MEAN.to(x.device)) / STD.to(x.device)
    x = v.stem(x)
    l2 = v.layer2(v.layer1(x))
    l3 = v.layer3(l2)
    return [l2, l3], v.attnpool(v.layer4(l3))


def xdog(gray, sigma=0.8, k=4.5, gamma=0.98, eps=-0.1, phi=200):
    """Kantenkarte (XDoG, Winnemöller 2012). k = 4,5 wie in der Stilisierung üblich; mit k = 1,6 bleibt sie leer."""
    g = gray.astype(np.float32) / 255
    d = cv2.GaussianBlur(g, (0, 0), sigma) - gamma * cv2.GaussianBlur(g, (0, 0), sigma * k)
    e = np.where(d >= eps, 1.0, 1 + np.tanh(phi * (d - eps)))
    return 1 - np.clip(e, 0, 1)                                         # 1 = Kante


def saliency(v, img):
    """Wo das CLIP-Bildmerkmal empfindlich ist (Gradient), mal Kanten -> Wahrscheinlichkeit für Startpunkte."""
    x = img.clone().requires_grad_(True)
    _, fc = clip_feats(v, x)
    fc.norm().backward()
    g = cv2.GaussianBlur(x.grad.abs().sum(1)[0].cpu().numpy(), (0, 0), 4)
    gray = img[0].mean(0).cpu().numpy()
    s = g / (g.max() + 1e-9) * (0.2 + xdog((gray * 255).astype(np.uint8)))
    s[gray > 0.97] = 0                                                   # nicht auf leeren Hintergrund
    return s / s.sum()


def init_strokes(sal, n, rng):
    idx = rng.choice(sal.size, size=n, replace=False, p=sal.ravel())
    ys, xs = np.divmod(idx, SIZE)
    pts = [np.stack([xs, ys], 1).astype(np.float32) + 0.5]
    for _ in range(3):                                                   # wie im Paper: kleine Zufallsschritte
        pts.append(pts[-1] + rng.uniform(-0.05, 0.05, (n, 2)).astype(np.float32) * SIZE)
    return np.stack(pts, 1)                                              # [n, 4, 2]


def sketch(v, img, n_strokes, iters, device, seed=0, width=1.5, n_aug=4, progress=None, cancelled=None, every=25):
    """Optimiert n_strokes Striche für das Bild img [1, 3, 224, 224] (0..1, weißer Hintergrund).
    progress(it, pts, werte) wird alle `every` Schritte aufgerufen, werte = Mittel seit der letzten Meldung:
    form (Abweichung in den CLIP-Formschichten, kleiner = besser), sim (CLIP-Ähnlichkeit 0..1, größer = besser),
    loss (die optimierte Zielgröße form + 0,1 × (1 − sim)). cancelled() bricht ab (Zwischenstand bleibt)."""
    rng = np.random.default_rng(seed)
    torch.manual_seed(seed)
    pts = torch.tensor(init_strokes(saliency(v, img), n_strokes, rng), device=device, requires_grad=True)
    renderer = clipdraw.Renderer(SIZE, device)
    opt = torch.optim.Adam([pts], lr=1.0)
    aug = T.Compose([T.RandomPerspective(fill=1, p=1.0, distortion_scale=0.5),
                     T.RandomResizedCrop(SIZE, scale=(0.8, 0.8), ratio=(1.0, 1.0), antialias=True)])
    acc_form = acc_sim = 0.0
    n_acc = 0
    for it in range(1, iters + 1):
        if cancelled and cancelled():
            break
        drawing = renderer.render(pts, width / 2)[None, None].expand(1, 3, SIZE, SIZE)
        batch = torch.cat([aug(torch.cat([drawing, img], 0)) for _ in range(n_aug)], 0)   # gleiche Verzerrung für beide
        conv, fc = clip_feats(v, batch)
        sk, ph = slice(0, None, 2), slice(1, None, 2)
        form = sum(F.mse_loss(c[sk], c[ph]) for c in conv)
        sim = F.cosine_similarity(fc[sk], fc[ph]).mean()
        loss = form + 0.1 * (1 - sim)
        acc_form, acc_sim, n_acc = acc_form + form.detach(), acc_sim + sim.detach(), n_acc + 1   # ohne Warten auf die GPU
        opt.zero_grad()
        loss.backward()
        opt.step()
        with torch.no_grad():
            pts.clamp_(0, SIZE)
        if progress and (it % every == 0 or it == iters):
            f, si = float(acc_form) / n_acc, float(acc_sim) / n_acc
            progress(it, pts.detach(), {"form": f, "sim": si, "loss": f + 0.1 * (1 - si)})
            acc_form = acc_sim = 0.0
            n_acc = 0
    return pts.detach()


def make(img, device, strokes=64, iters=2000, pen_mm=0.5, height_mm=87.0, width_mm=None, remove_bg=True, seed=0,
         aspect=0.8, progress=None, cancelled=None):
    """Foto -> CLIPasso-Skizze im selben Zuschnitt und Format wie oneline.make (eine Variante mit Stiftheben).
    progress(dict) erhält Zwischenstände mit Polylinien im Porträt-Format."""
    t0 = time.perf_counter()
    report = progress or (lambda d: None)
    report({"stage": "Gesicht finden …"})
    faces = oneline.detect_faces(img)
    crop, face_box = oneline.portrait_crop(img, aspect, faces)
    s = 768 / max(crop.shape[:2])                                        # gleiche Arbeitsauflösung wie das Porträt
    small = cv2.resize(crop, (max(8, round(crop.shape[1] * s)), max(8, round(crop.shape[0] * s))), interpolation=cv2.INTER_AREA)
    H, W = small.shape[:2]
    mm_per_pixel = height_mm / H
    if width_mm is not None:
        mm_per_pixel = min(width_mm / W, mm_per_pixel)
    pen_px = pen_mm / mm_per_pixel
    white = small
    if remove_bg:
        report({"stage": "Hintergrund entfernen …"})
        m = oneline.person_mask(small, device)[..., None]
        white = (small * m + 255 * (1 - m)).astype(np.uint8)
    S = max(W, H)
    ox, oy = (S - W) // 2, (S - H) // 2
    sq = np.full((S, S, 3), 255, np.uint8)
    sq[oy:oy + H, ox:ox + W] = white
    rgb = cv2.cvtColor(cv2.resize(sq, (SIZE, SIZE), interpolation=cv2.INTER_AREA), cv2.COLOR_BGR2RGB)
    x = torch.from_numpy(rgb).float().div(255).permute(2, 0, 1)[None].to(device)
    report({"stage": "Lade CLIP RN101 …"})
    v = load_rn101(device)

    def to_frame(pts):
        return [(np.asarray(q) * S / SIZE - (ox, oy)).round(2).tolist() for q in clipdraw.sample_polylines(pts)]

    history = []                                                         # [Schritt, Zielgröße, Ähnlichkeit]

    def on_step(it, pts, m):
        history.append([it, round(m["loss"], 5), round(m["sim"], 4)])
        report({"stage": "Skizze entsteht …", "iter": it, "total": iters, "polys": to_frame(pts), "w": W, "h": H,
                "metrics": {"form": round(m["form"], 5), "sim": round(m["sim"], 4), "loss": round(m["loss"], 5),
                            "history": history}})

    report({"stage": "Skizze entsteht …", "iter": 0, "total": iters})
    pts = sketch(v, x, int(strokes), int(iters), device, seed=seed, width=pen_px * SIZE / S,
                 progress=on_step, cancelled=cancelled)
    polys = to_frame(pts)
    length = sum(vision.poly_len(p) for p in polys)
    secs = time.perf_counter() - t0
    variant = {"points": int(strokes), "strokes": int(strokes), "style": "clipasso", "pen_lift": True, "polys": polys,
               "length_px": round(length, 1), "jumps": 0, "jump_px": 0.0, "pen_px": round(pen_px, 3),
               "t_stipple": 0.0, "t_tsp": round(secs, 2),
               "preview": vision.encode_image(oneline.render_strokes([np.asarray(p) for p in polys], W, H, width=pen_px),
                                              "png", max_dim=900)}
    return {"variants": [variant], "w": W, "h": H, "face": face_box is not None, "timings": {"clipasso": round(secs, 2)},
            "photo": vision.encode_image(small, "jpg", 88, 900), "ms": round(secs * 1000)}
