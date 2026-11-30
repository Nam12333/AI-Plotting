"""Mensch + KI zeichnen gemeinsam.

Ein Besucher kritzelt etwas auf die Karte im Plotter. Die Kamera (von oben, kalibriert) sieht die Karte,
die Striche werden in Plotter-Koordinaten übertragen, Stable Diffusion Turbo (Bild-zu-Bild) entwickelt daraus
eine Zeichnung, und nur die NEUEN Linien werden zurückgegeben – der Plotter ergänzt passgenau auf demselben Papier."""
import threading

import cv2
import numpy as np
import torch

import txt2img
import vision

_i2i = None
_lock = threading.Lock()

STYLE = ("a playful black ink line drawing of {p}, built around the given sketch, with extra details, "
         "clean continuous outlines, white paper background, no shading, no color, no text")


def _pipe(device):
    global _i2i
    with _lock:
        if _i2i is None:
            from diffusers import AutoPipelineForImage2Image
            _i2i = AutoPipelineForImage2Image.from_pipe(txt2img._load(device))
            _i2i.set_progress_bar_config(disable=True)
        return _i2i


def rectify_card(frame, corners_norm, work_w, work_h, height=480):
    """Kamerabild -> Draufsicht des Arbeitsbereichs (Breite:Höhe wie die Karte, Vielfache von 8)."""
    fh, fw = frame.shape[:2]
    cam = np.asarray(corners_norm, np.float32).reshape(4, 2) * np.array([fw, fh], np.float32)
    s = height / work_h
    RW, RH = int(round(work_w * s / 8)) * 8, int(round(height / 8)) * 8
    dst = np.array([[0, 0], [RW, 0], [RW, RH], [0, RH]], np.float32)
    M = cv2.getPerspectiveTransform(cam, dst)
    rect = cv2.warpPerspective(frame, M, (RW, RH), flags=cv2.INTER_AREA, borderMode=cv2.BORDER_REPLICATE)
    return rect, RW / work_w, RH / work_h


def complete(frame, corners, work_w, work_h, margin, prompt, device, n=4, strength=0.8, seed=0, pen_mm=0.5,
             steps_per_mm=10.5):
    rect, sx, sy = rectify_card(frame, corners, work_w, work_h)
    RH, RW = rect.shape[:2]
    px_mm = sx * steps_per_mm
    pen_px = max(1.0, pen_mm * px_mm)
    # 1) Striche des Besuchers finden (dunkel auf hellem Papier)
    ink = vision.ink_map(vision.to_gray(rect))
    b = (ink > 0.35).astype(np.uint8)
    nb, lab, stats, _ = cv2.connectedComponentsWithStats(b)
    keep = np.zeros(nb, bool)
    keep[1:] = stats[1:, cv2.CC_STAT_AREA] >= max(12, int(pen_px * pen_px * 3))
    b = keep[lab].astype(np.uint8)
    border = max(3, int(0.015 * RW))
    b[:border] = 0; b[-border:] = 0; b[:, :border] = 0; b[:, -border:] = 0
    if b.sum() < 30:
        raise ValueError("Auf der Karte ist noch nichts gezeichnet – erst ein paar Striche malen (dunkler Stift)")
    # Sauberes Eingangsbild: die Striche schwarz auf weiß
    sketch = np.full((RH, RW, 3), 255, np.uint8)
    sk = cv2.dilate(b, np.ones((3, 3), np.uint8))
    sketch[sk > 0] = (20, 20, 20)
    # 2) Bild-KI entwickelt die Skizze weiter
    pipe = _pipe(device)
    from PIL import Image
    init = Image.fromarray(cv2.cvtColor(sketch, cv2.COLOR_BGR2RGB))
    p = (prompt or "").strip() or "something whimsical and surprising"
    # Varianten von dezent bis wild: Stärke um den gewählten Wert gestaffelt
    base = float(np.clip(strength, 0.4, 0.95))
    out = []
    for i in range(n):
        st = float(np.clip(base + (i - (n - 1) / 2) * 0.08, 0.4, 0.97))
        g = torch.Generator(device.type).manual_seed(int(seed) + i)
        with torch.inference_mode():
            out += pipe(prompt=STYLE.format(p=p), negative_prompt=txt2img.NEGATIVE, image=init, strength=st,
                        num_inference_steps=8, guidance_scale=2.0, generator=g).images
    # 3) Linien der KI-Bilder, ohne das, was schon auf der Karte ist
    existing = cv2.distanceTransform((1 - cv2.dilate(b, np.ones((3, 3), np.uint8))).astype(np.uint8), cv2.DIST_L2, 3)
    near = existing < max(2.5 * pen_px, 4)
    variants = []
    for im in out:
        a = cv2.cvtColor(np.asarray(im), cv2.COLOR_RGB2BGR)
        a = cv2.resize(a, (RW, RH), interpolation=cv2.INTER_CUBIC)
        lines = vision.ink_map(cv2.GaussianBlur(vision.to_gray(a), (0, 0), 0.8))
        lines[near] = 0
        lines[:border] = 0; lines[-border:] = 0; lines[:, :border] = 0; lines[:, -border:] = 0
        polys = vision.vectorize_map(lines, 0.42, max(6 * pen_px, 8))
        world = []
        x0, x1 = -work_w / 2 + margin, work_w / 2 - margin
        for q in polys:
            w = [[float(u / sx - work_w / 2), float(v / sy)] for u, v in q]
            w = [[min(x1, max(x0, x)), min(work_h - margin, max(margin, y))] for x, y in w]
            if len(w) >= 2:
                world.append(w)
        # Vorschau: Karte grau, Besucher-Striche schwarz, KI-Ergänzung blau
        pv = cv2.cvtColor(cv2.cvtColor(rect, cv2.COLOR_BGR2GRAY), cv2.COLOR_GRAY2BGR)
        pv = (pv * 0.35 + 165).astype(np.uint8)
        pv[b > 0] = (25, 25, 25)
        for q in polys:
            cv2.polylines(pv, [np.int32(q).reshape(-1, 1, 2)], False, (230, 120, 40), max(2, int(round(pen_px))), cv2.LINE_AA)
        variants.append({"polys": world, "preview": vision.encode_image(pv, "jpg", 85, 900),
                         "ai": vision.encode_image(a, "jpg", 80, 600), "lines": len(world)})
    return {"variants": variants, "sketch": vision.encode_image(sketch, "png", max_dim=900), "w": RW, "h": RH}
