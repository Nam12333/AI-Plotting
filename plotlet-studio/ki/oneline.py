"""Eine-Linie-Porträt (TSP-Art).

1. Gesicht finden, Kopf + Schultern ausschneiden, Hintergrund per Personen-Segmentierung entfernen
2. Dichtekarte = Tonwert (Dunkelheit) + KI-Linienkarte (damit Augen, Mund und Konturen scharf bleiben)
3. Gewichtetes Stippling: N Punkte, verteilt per Voronoi-Relaxation (Lloyd, Secord 2002) auf der GPU
4. Eine einzige Linie durch alle Punkte: Problem des Handlungsreisenden, Nächster-Nachbar + 2-opt mit Nachbarlisten
"""
import math
import os
import threading
import time

import cv2
import numpy as np
import torch
from scipy.spatial import cKDTree

from paths import MODELS_DIR
import lineart
import vision

os.environ.setdefault("TORCH_HOME", str(MODELS_DIR / "torch"))

# --------------------------------------------------------------------------- Gesicht (YuNet, in OpenCV eingebaut)

_yunet = None
_yunet_lock = threading.Lock()


def detect_faces(img: np.ndarray, smile: bool = False):
    """Gesichter (größtes zuerst): dict mit Box (x, y, w, h), Gesichtspunkten und score, in Pixeln.
    Punkte: rechtes Auge, linkes Auge, Nase, rechter Mundwinkel, linker Mundwinkel."""
    global _yunet
    with _yunet_lock:
        if _yunet is None:
            from huggingface_hub import hf_hub_download
            path = hf_hub_download("opencv/face_detection_yunet", "face_detection_yunet_2023mar.onnx", cache_dir=str(MODELS_DIR))
            _yunet = cv2.FaceDetectorYN.create(path, "", (320, 320), 0.7, 0.3, 50)
        h, w = img.shape[:2]
        faces, s, pad = None, 1.0, 0
        # Erst normal suchen; bei Nahaufnahmen (Gesicht füllt das Bild) kleiner und mit Rand erneut versuchen
        for size, padf in ((960, 0.0), (480, 0.25), (320, 0.4)):
            s = min(1.0, size / max(h, w))
            small = cv2.resize(img, (max(1, round(w * s)), max(1, round(h * s)))) if s < 1 else img
            pad = int(round(max(small.shape[:2]) * padf))
            if pad:
                small = cv2.copyMakeBorder(small, pad, pad, pad, pad, cv2.BORDER_REPLICATE)
            _yunet.setInputSize((small.shape[1], small.shape[0]))
            _, faces = _yunet.detect(small)
            if faces is not None and len(faces):
                break
    out = []
    if faces is None:
        return out
    for f in sorted(faces, key=lambda f: -f[2] * f[3]):
        f = f.copy()
        f[[0, 1, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13]] -= pad      # Rand nur von Positionen abziehen, nicht von Breite/Höhe
        f[:14] = f[:14] / s
        lm = f[4:14].reshape(5, 2)
        eye = float(np.linalg.norm(lm[0] - lm[1]))
        mouth = float(np.linalg.norm(lm[3] - lm[4]))
        out.append({"box": [float(f[0]), float(f[1]), float(f[2]), float(f[3])], "landmarks": lm.round(1).tolist(),
                    "mouth_ratio": round(mouth / max(eye, 1e-6), 4), "score": round(float(f[14]), 3)})
    return out


def portrait_crop(img: np.ndarray, aspect: float = 0.8, faces=None):
    """Kopf + Schultern um das größte Gesicht (Breite/Höhe = aspect). Ohne Gesicht: mittiger Ausschnitt."""
    h, w = img.shape[:2]
    if faces is None:
        faces = detect_faces(img)
    if faces:
        x, y, fw, fh = faces[0]["box"]
        ch = fh * 3.0
        cw = ch * aspect
        cx, cy = x + fw / 2, y + fh * 0.8           # Platz für Haare oben, Schultern unten
    else:
        ch = min(h, w / aspect)
        cw = ch * aspect
        cx, cy = w / 2, h / 2
    x0, y0 = int(round(cx - cw / 2)), int(round(cy - ch / 2))
    x1, y1 = int(round(x0 + cw)), int(round(y0 + ch))
    # Über den Bildrand hinaus mit Weiß auffüllen statt zu verzerren
    pad = max(0, -x0, -y0, x1 - w, y1 - h)
    if pad:
        img = cv2.copyMakeBorder(img, pad, pad, pad, pad, cv2.BORDER_CONSTANT, value=(255, 255, 255))
        x0, y0, x1, y1 = x0 + pad, y0 + pad, x1 + pad, y1 + pad
    face_box = None
    if faces:
        face_box = [x + pad - x0, y + pad - y0, fw, fh]     # Gesicht in Ausschnitt-Koordinaten
    return img[y0:y1, x0:x1], face_box


# --------------------------------------------------------------------------- Personen-Segmentierung

_seg = None
_seg_lock = threading.Lock()


def person_mask(img: np.ndarray, device) -> np.ndarray:
    """0..1-Maske der Person (DeepLabV3, Klasse „person“)."""
    global _seg
    from torchvision.models.segmentation import deeplabv3_mobilenet_v3_large, DeepLabV3_MobileNet_V3_Large_Weights
    with _seg_lock:
        if _seg is None:
            _seg = deeplabv3_mobilenet_v3_large(weights=DeepLabV3_MobileNet_V3_Large_Weights.DEFAULT).eval().to(device)
        h, w = img.shape[:2]
        s = 520 / max(h, w)
        rgb = cv2.cvtColor(cv2.resize(img, (max(8, round(w * s)), max(8, round(h * s))), interpolation=cv2.INTER_AREA), cv2.COLOR_BGR2RGB)
        x = torch.from_numpy(rgb).float().div(255).permute(2, 0, 1)[None].to(device)
        mean = torch.tensor([0.485, 0.456, 0.406], device=device)[:, None, None]
        std = torch.tensor([0.229, 0.224, 0.225], device=device)[:, None, None]
        with torch.no_grad():
            out = _seg((x - mean) / std)["out"][0]
            prob = out.softmax(0)[15].float().cpu().numpy()     # 15 = person
    m = cv2.resize(prob, (w, h), interpolation=cv2.INTER_LINEAR)
    m = cv2.GaussianBlur(m, (0, 0), max(1.0, min(h, w) / 150))
    return np.clip((m - 0.3) / 0.4, 0, 1)


# --------------------------------------------------------------------------- Dichtekarte

def density_map(img: np.ndarray, device, mask=None, gamma: float = 2.5, edge: float = 1.0, size: int = 512,
                cut: float = 0.4, edge_blur: float = 1.2, face_box=None, face_weight: float = 0.97,
                face_edge: float = 2.0, falloff: float = 3.0):
    h, w = img.shape[:2]
    s = size / max(h, w)
    W, H = max(8, round(w * s)), max(8, round(h * s))
    small = cv2.resize(img, (W, H), interpolation=cv2.INTER_AREA)
    gray = vision.to_gray(small)
    gray = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8, 8)).apply(gray)
    g = gray.astype(np.float32) / 255
    lo, hi = np.percentile(g, 1), np.percentile(g, 99)
    g = np.clip((g - lo) / max(hi - lo, 1e-3), 0, 1)
    # cut: helle Töne werden ganz leer (bei TSP-Art entscheidend für den Kontrast)
    dark = np.clip((1 - g - cut) / (1 - cut), 0, 1) ** gamma
    dens = dark
    # Gesichtsbereich (weiche Ellipse um das erkannte Gesicht) – dort zählen Konturen mehr, außen wird es lockerer
    face = None
    if face_box is not None:
        fx, fy, fw, fh = [v * s for v in face_box]
        yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
        d2 = ((xx - (fx + fw / 2)) / (fw * 0.75)) ** 2 + ((yy - (fy + fh * 0.5)) / (fh * 0.8)) ** 2
        face = np.exp(-0.5 * np.maximum(d2 - 0.5, 0) * falloff)
    if edge > 0:
        lin = vision.normalize_ink(lineart.line_map(small, "realistic", device, resolution=max(W, H)))
        if edge_blur > 0:   # dünnen Linien etwas „Masse“ geben, damit dort genug Punkte landen
            lin = np.clip(cv2.GaussianBlur(lin, (0, 0), edge_blur) * 1.6, 0, 1)
        e = edge * (1 + face_edge * face) if face is not None else edge
        dens = np.clip(dark * (1 - 0.35 * edge) + e * lin, 0, 1)
    if mask is not None:
        m = cv2.resize(mask, (W, H), interpolation=cv2.INTER_LINEAR)
        dens = dens * m
    if face is not None and face_weight > 0:
        # Wie ein Zeichner: im Gesicht viel Detail, zu Schultern und Rand hin lockerer
        dens = dens * ((1 - face_weight) + face_weight * face)
    dens[dens < 0.04] = 0
    return dens, small


# --------------------------------------------------------------------------- Stippling (GPU)

def stipple(dens: np.ndarray, n: int, device, iters: int = 30, seed: int = 0):
    """Gewichtete Voronoi-Relaxation: n Punkte, deren Dichte der Karte folgt."""
    H, W = dens.shape
    ys, xs = np.nonzero(dens > 0)
    if len(xs) < n:
        raise ValueError("Zu wenig Bildinhalt – ist eine Person zu sehen und das Bild nicht zu hell?")
    wts = torch.from_numpy(dens[ys, xs].astype(np.float32)).to(device)
    pix = torch.from_numpy(np.stack([xs, ys], 1).astype(np.float32) + 0.5).to(device)
    g = torch.Generator(device=device.type).manual_seed(seed)
    idx = torch.multinomial(wts, n, replacement=False, generator=g)
    pts = pix[idx] + (torch.rand(n, 2, device=device, generator=g) - 0.5)
    chunk = max(4096, int(2.5e8 // max(n, 1) // 4))
    for _ in range(iters):
        wsum = torch.zeros(n, device=device)
        csum = torch.zeros(n, 2, device=device)
        for i in range(0, len(pix), chunk):
            p = pix[i:i + chunk]
            wi = wts[i:i + chunk]
            nearest = torch.cdist(p, pts).argmin(1)
            wsum.index_add_(0, nearest, wi)
            csum.index_add_(0, nearest, p * wi[:, None])
        ok = wsum > 1e-6
        pts[ok] = csum[ok] / wsum[ok, None]
        bad = (~ok).sum().item()
        if bad:      # leere Zellen an eine zufällige dunkle Stelle setzen
            pts[~ok] = pix[torch.multinomial(wts, bad, replacement=True, generator=g)]
    return pts.cpu().numpy().astype(np.float64)


# --------------------------------------------------------------------------- TSP

def tsp_path(pts: np.ndarray, k: int = 10, time_limit: float = 6.0):
    """Kurze Rundreise durch alle Punkte (Nächster Nachbar + 2-opt mit Nachbarlisten),
    an der längsten Kante aufgeschnitten -> offener Pfad."""
    n = len(pts)
    tree = cKDTree(pts)
    # Nächster Nachbar als Startlösung
    visited = np.zeros(n, bool)
    tour = np.empty(n, np.int64)
    cur = int(np.argmin(pts[:, 1] * 10000 + pts[:, 0]))
    kk = min(n, 16)
    for i in range(n):
        tour[i] = cur
        visited[cur] = True
        if i == n - 1:
            break
        nxt = -1
        q = kk
        while nxt < 0:
            _, cand = tree.query(pts[cur], k=min(q, n))
            cand = np.atleast_1d(cand)
            free = cand[~visited[cand]]
            if len(free):
                nxt = int(free[0])
            elif q >= n:
                rest = np.nonzero(~visited)[0]
                nxt = int(rest[np.argmin(((pts[rest] - pts[cur]) ** 2).sum(1))])
            else:
                q = min(n, q * 4)
        cur = nxt
    # 2-opt mit Nachbarlisten und „don't look bits“
    _, nbr = tree.query(pts, k=min(k + 1, n))
    nbr = nbr[:, 1:]
    pos = np.empty(n, np.int64)
    pos[tour] = np.arange(n)
    P = pts

    def d(a, b):
        return math.hypot(P[a, 0] - P[b, 0], P[a, 1] - P[b, 1])

    active = list(range(n))
    in_q = np.ones(n, bool)
    t_end = time.time() + time_limit
    while active and time.time() < t_end:
        a = active.pop()
        in_q[a] = False
        improved = False
        for direction in (1, -1):
            i = pos[a]
            b = tour[(i + direction) % n]
            dab = d(a, b)
            for c in nbr[a]:
                dac = d(a, c)
                if dac >= dab:
                    break
                j = pos[c]
                dd = tour[(j + direction) % n]
                if c == b or dd == a:
                    continue
                gain = dab + d(c, dd) - dac - d(b, dd)
                if gain > 1e-9:
                    # Segment zwischen b und c umkehren
                    if direction == 1:
                        lo, hi = (i + 1) % n, j
                    else:
                        lo, hi = j, (i - 1) % n
                    if lo <= hi:
                        seg = tour[lo:hi + 1][::-1].copy()
                        tour[lo:hi + 1] = seg
                        pos[seg] = np.arange(lo, hi + 1)
                    else:   # über das Ende hinweg: den kürzeren Rest umkehren
                        inner_lo, inner_hi = hi + 1, lo - 1
                        seg = tour[inner_lo:inner_hi + 1][::-1].copy()
                        tour[inner_lo:inner_hi + 1] = seg
                        pos[seg] = np.arange(inner_lo, inner_hi + 1)
                    for v in (a, b, c, dd):
                        if not in_q[v]:
                            in_q[v] = True
                            active.append(v)
                    improved = True
                    break
            if improved:
                break
    tour = fix_long_edges(P, tour, time_limit=max(0.5, t_end - time.time()))
    # An der längsten Kante aufschneiden
    seq = P[tour]
    edges = np.linalg.norm(np.roll(seq, -1, 0) - seq, axis=1)
    cut = int(np.argmax(edges))
    path = np.roll(seq, -(cut + 1), 0)
    return path


def fix_long_edges(P: np.ndarray, tour: np.ndarray, time_limit: float = 3.0):
    """2-opt für die längsten Kanten gegen ALLE anderen Kanten (vektorisiert).
    Nachbarlisten übersehen lange Sprünge quer durchs Bild – genau die sieht man aber im Porträt."""
    n = len(tour)
    t_end = time.time() + time_limit
    for _ in range(50):
        seq = P[tour]
        nxt = np.roll(seq, -1, 0)
        elen = np.linalg.norm(nxt - seq, axis=1)
        order = np.argsort(-elen)[:max(20, n // 20)]
        thresh = np.median(elen) * 3
        changed = 0
        for i in order:
            if time.time() > t_end:
                return tour
            seq = P[tour]
            nxt = np.roll(seq, -1, 0)
            a, b = seq[i], nxt[i]
            dab = np.hypot(*(a - b))
            if dab < thresh:
                break
            # Gewinn für alle Kanten (j, j+1): neue Kanten (a, t_j) und (b, t_j+1)
            gain = dab + np.hypot(*(seq - nxt).T) - np.hypot(*(seq - a).T) - np.hypot(*(nxt - b).T)
            gain[[i, (i - 1) % n, (i + 1) % n]] = 0
            j = int(np.argmax(gain))
            if gain[j] <= 1e-9:
                continue
            lo, hi = (i + 1, j) if i < j else (j + 1, i)
            tour[lo:hi + 1] = tour[lo:hi + 1][::-1].copy()
            changed += 1
        if not changed:
            break
    return tour


def chaikin(p: np.ndarray, iters: int = 1):
    for _ in range(iters):
        q = 0.75 * p[:-1] + 0.25 * p[1:]
        r = 0.25 * p[:-1] + 0.75 * p[1:]
        p = np.vstack([p[:1], np.stack([q, r], 1).reshape(-1, 2), p[-1:]])
    return p


# --------------------------------------------------------------------------- Gesichtszüge (Segmentierung + Konturen)

# Zonen des Gesichts-Segmentierungsmodells (SegFormer, CelebAMask-HQ)
BG, SKIN, NOSE, GLASSES, LEYE, REYE, LBROW, RBROW, LEAR, REAR, MOUTH, ULIP, LLIP, HAIR, HAT, EARRING, NECKLACE, NECK, CLOTH = range(19)
# Wie viel Schattierung jede Zone bekommt: Augen und Brauen voll, Haut nur in Schatten, Kleidung kaum
TONE = np.zeros(19, np.float32)
TONE[[SKIN, NOSE, LEYE, REYE, LBROW, RBROW, LEAR, REAR, MOUTH, ULIP, LLIP, HAIR, HAT, GLASSES, NECK, CLOTH, EARRING, NECKLACE]] = \
    [0.30, 0.45, 1.0, 1.0, 1.0, 1.0, 0.30, 0.30, 0.9, 0.85, 0.85, 0.35, 0.3, 0.9, 0.08, 0.0, 0.2, 0.2]
FACE_PARTS = [SKIN, NOSE, LEYE, REYE, LBROW, RBROW, LEAR, REAR, MOUTH, ULIP, LLIP, GLASSES]

_parser = None
_parser_lock = threading.Lock()


def face_parse(img: np.ndarray, device) -> np.ndarray:
    """Zonenkarte (0..18) in Bildgröße."""
    global _parser
    from transformers import SegformerForSemanticSegmentation
    with _parser_lock:
        if _parser is None:
            m = SegformerForSemanticSegmentation.from_pretrained("jonathandinu/face-parsing", cache_dir=str(MODELS_DIR))
            _parser = m.eval().to(device)
        h, w = img.shape[:2]
        rgb = cv2.cvtColor(cv2.resize(img, (512, 512), interpolation=cv2.INTER_AREA), cv2.COLOR_BGR2RGB)
        x = torch.from_numpy(rgb).float().div(255).permute(2, 0, 1)[None].to(device)
        mean = torch.tensor([0.485, 0.456, 0.406], device=device)[:, None, None]
        std = torch.tensor([0.229, 0.224, 0.225], device=device)[:, None, None]
        with torch.no_grad():
            logits = _parser(pixel_values=(x - mean) / std).logits
            logits = torch.nn.functional.interpolate(logits, size=(h, w), mode="bilinear", align_corners=False)
            return logits.argmax(1)[0].byte().cpu().numpy()


def _mask_contours(mask: np.ndarray, min_area: float, eps: float, blur: float):
    m = cv2.GaussianBlur(mask.astype(np.float32), (0, 0), blur) > 0.5
    cnts, _ = cv2.findContours(m.astype(np.uint8), cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)
    out = []
    for c in cnts:
        if cv2.contourArea(c) < min_area:
            continue
        a = cv2.approxPolyDP(c, eps, True).reshape(-1, 2).astype(np.float64)
        out.append(np.vstack([a, a[:1]]))
    return out


def _resample_poly(p: np.ndarray, step: float, keep_ends: bool = False) -> np.ndarray:
    seg = np.linalg.norm(np.diff(p, axis=0), axis=1)
    cum = np.concatenate([[0], np.cumsum(seg)])
    if cum[-1] < step:
        return p[[0, -1]] if keep_ends and cum[-1] > 0 else p[:1]
    t = np.arange(0, cum[-1], step)
    if keep_ends:
        t = np.append(t, cum[-1])
    return np.stack([np.interp(t, cum, p[:, 0]), np.interp(t, cum, p[:, 1])], 1)


def prepare_contours(small, labels, person, device, detail, pen_px, penlift, eyes):
    """Erkennt die Konturen einmal für alle Punktbudgets eines Fotos."""
    H, W = labels.shape
    sc = max(H, W) / 512
    lab = labels.copy()
    if person is not None:
        lab[(person < 0.3) & (lab != BG)] = BG          # Hintergrund-Reste entfernen
    # 1) Konturen, nach Wichtigkeit sortiert (bei knappem Punkte-Budget fallen die hinteren weg)
    groups = []
    for cls, area in (([LEYE], 20), ([REYE], 20), ([LBROW], 25), ([RBROW], 25), ([ULIP, LLIP, MOUTH], 40), ([GLASSES], 60)):
        groups.append((0, _mask_contours(np.isin(lab, cls), area * sc * sc, 0.8 * sc, 1.0 * sc)))
    face = np.isin(lab, FACE_PARTS)
    groups.append((1, _mask_contours(face, 2000 * sc * sc, 1.2 * sc, 2.5 * sc)))                 # Gesichtsform
    groups.append((2, _mask_contours(np.isin(lab, [HAIR, HAT]), 1500 * sc * sc, 1.5 * sc, 3 * sc)))  # Frisur
    groups.append((1, _mask_contours(lab != BG, 4000 * sc * sc, 2.0 * sc, 4 * sc)))              # Silhouette / Schultern
    # KI-Linien: Nase, Lachfalten, Haarsträhnen, Kragen – aber nicht dort, wo schon eine Kontur liegt
    # (sonst entstehen doppelte Linien, die mit einem echten Stift zu Klecksen verlaufen)
    pen = pen_px if pen_px else 4.4 * sc / 1.5
    ink = vision.normalize_ink(lineart.line_map(small, "realistic", device, resolution=max(W, H))) if detail > 0 else None
    drawn = np.zeros((H, W), np.uint8)
    for _, qs in groups:
        for q in qs:
            cv2.polylines(drawn, [np.int32(q).reshape(-1, 1, 2)], False, 1, max(1, int(round(4 * pen))))
    # Feine Lid- und Lippenlinien bekommen ein eigenes Längenlimit. YuNet lokalisiert
    # auch Augen hinter einer Brille; die Strichform selbst kommt aus dem Foto.
    fine = np.zeros((H, W), np.uint8)
    if penlift and detail > 0:
        fine[np.isin(lab, [LEYE, REYE, MOUTH, ULIP, LLIP])] = 1
        if eyes is not None:
            span = np.linalg.norm(eyes[0] - eyes[1])
            axes = (max(1, round(0.23 * span)), max(1, round(0.13 * span)))
            for center in eyes:
                cv2.ellipse(fine, tuple(np.rint(center).astype(int)), axes, 0, 0, 360, 1, -1)
        # Bereits gezeichnete Konturen aussparen, aber unmittelbar benachbarte
        # Details behalten, wenn sie in echter Stiftbreite getrennt bleiben.
        kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (int(pen) | 1, int(pen) | 1))
        occupied = cv2.erode(drawn, kernel)
        strokes = vision.vectorize_map(ink * fine * (1 - occupied), 0.43 / max(detail, 0.3),
                                      max(4 * sc, 2.5 * pen), close=False)
        groups.append((0, [np.asarray(p, np.float64) for p in strokes]))
    if ink is not None:
        ink = ink * (1 - drawn) * (1 - fine)
    inner = cv2.dilate(face.astype(np.uint8), np.ones((5, 5), np.uint8)) > 0
    hair = np.isin(lab, [HAIR, HAT])
    for prio, region, thr, minl, minpen in ((1, inner, 0.45, 14, 9), (4, hair, 0.55, 22, 9), (5, np.isin(lab, [NECK, CLOTH]), 0.6, 30, 25)):
        if detail <= 0:
            break
        polys = vision.vectorize_map(ink * region, thr / max(detail, 0.3), max(minl * sc, minpen * pen), close=False)
        groups.append((prio, [np.asarray(q, np.float64) for q in polys if len(q) >= 2]))
    # Aneinanderstoßende Stücke zusammenfassen und Krümel weglassen (jedes Stück kostet sonst eine Verbindungslinie)
    merged = []
    for prio, qs in groups:
        if not penlift:
            qs = vision.merge_polylines([q.tolist() for q in qs], tol=3.5 * sc)
        merged.append((prio, [np.asarray(q, np.float64) for q in qs if len(q) >= 2 and vision.poly_len(q) >= 8 * sc]))
    return lab, merged


def feature_points(small, lab, groups, device, n, seed=0, gamma=2.0, cut=0.35,
                   contour_share=0.55, iters=30, hatch=True, pen_px=None, penlift=False, flow_field=None, eyes=None):
    """Verteilt das jeweilige Punktebudget auf Konturen und Schraffur."""
    H, W = lab.shape
    sc = max(H, W) / 512
    # 2) Punkte-Budget: Konturen bekommen contour_share der Punkte
    budget = max(50, int(n * contour_share))
    lines = sorted(((prio, q) for prio, qs in groups for q in qs), key=lambda t: t[0])
    total = sum(float(np.linalg.norm(np.diff(q, axis=0), axis=1).sum()) for _, q in lines)
    step = max(2.0 * sc, total / budget)
    if step > 4.5 * sc:              # zu wenig Budget für alles: unwichtige Linien weglassen statt sie zu zerpflücken
        step, keep, acc = 4.5 * sc, [], 0.0
        for prio, q in lines:
            L = float(np.linalg.norm(np.diff(q, axis=0), axis=1).sum())
            if acc + L > budget * step and prio >= 2:
                continue
            keep.append((prio, q)); acc += L
        lines = keep
    strokes = [_resample_poly(q, step, keep_ends=penlift) for _, q in lines]
    strokes = [q for q in strokes if len(q) >= 2]
    cpts = np.vstack(strokes) if strokes else np.zeros((0, 2))
    # 3) Schattierung: Tonwert × Zonen-Gewicht, nicht direkt auf den Konturen
    gray = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8, 8)).apply(vision.to_gray(small))
    g = gray.astype(np.float32) / 255
    lo, hi = np.percentile(g[lab != BG], 2) if (lab != BG).any() else 0, np.percentile(g, 99)
    g = np.clip((g - lo) / max(hi - lo, 1e-3), 0, 1)
    near = np.zeros((H, W), np.uint8)
    for q in cpts.astype(np.int32):
        if 0 <= q[1] < H and 0 <= q[0] < W:
            near[q[1], q[0]] = 1
    near = cv2.dilate(near, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (int(7 * sc) | 1, int(7 * sc) | 1)))
    if hatch:
        # Eigene Dichte für die Schraffur: Haare voll, Hautschatten mittel, Augen/Brauen/Lippen nicht (sind Konturen)
        FLOW = np.zeros(19, np.float32)
        FLOW[[HAIR, HAT, SKIN, NOSE, NECK, LEAR, REAR, CLOTH]] = [1.0, 0.9, 0.32, 0.35, 0.35, 0.3, 0.3, 0.08]
        darkf = np.clip((1 - g - 0.12) / 0.88, 0, 1) ** 1.3
        fd = darkf * FLOW[lab]
        fd = fd * (1 - 0.6 * near)                      # nicht direkt auf die Konturen schraffieren
        fd = cv2.GaussianBlur(fd, (0, 0), 1.0 * sc)
        # Abstand der Schraffur in echter Stiftbreite: dunkelste Stellen 1,6 Stiftbreiten, sonst läuft es auf Papier zu
        pen = pen_px if pen_px else 4.4 * sc / 1.5
        d_min = 1.6 * pen * math.sqrt(2200 / max(n, 200))   # mehr Punkte = dichtere Schraffur
        d_min = max(d_min, 1.25 * pen)
        flows = flow_strokes(flow_field, fd, d_min, d_min * 5, sc, seed=seed)
        return strokes + pupil_strokes(vision.to_gray(small), lab, sc, pen, eyes), flows, fd
    dark = np.clip((1 - g - cut) / (1 - cut), 0, 1) ** gamma
    dens = dark * TONE[lab]
    dens = dens * (1 - 0.85 * near)
    dens[dens < 0.03] = 0
    # Schattierung nach echter Dunkelheit dosieren (helle Bilder bekommen weniger Kritzel statt erzwungener Punkte)
    n_tone = max(0, n - len(cpts))
    spacing = 5.0 * sc * math.sqrt(2200 / max(n, 200))      # mehr Punkte = dichtere Schattierung
    n_tone = min(n_tone, int(dens.sum() / spacing ** 2), int((dens > 0).sum() * 0.5))
    tpts = stipple(dens, n_tone, device, iters=iters, seed=seed) if n_tone >= 20 else np.zeros((0, 2))
    return strokes, tpts, dens


def order_strokes(strokes, time_limit: float = 3.0, return_parts: bool = False):
    """Verbindet Striche (jeder bleibt am Stück) zu EINER Linie mit möglichst kurzen Verbindungen.
    Offene Striche: Einstieg an einem der beiden Enden. Geschlossene Konturen (Augen, Lippen, Gesichtsform):
    Einstieg an der nächstgelegenen Stelle, einmal herum, Ausstieg am selben Punkt."""
    strokes = [np.asarray(q, np.float64) for q in strokes if len(q) >= 1]
    n = len(strokes)
    if n == 0:
        return np.zeros((0, 2))
    closed = [len(q) > 3 and np.linalg.norm(q[0] - q[-1]) < 1.5 for q in strokes]
    # Einstiegs-Kandidaten: (Strich, Index im Strich)
    cand, owner, where = [], [], []
    for i, q in enumerate(strokes):
        if closed[i]:
            idx = np.arange(0, len(q) - 1, max(1, (len(q) - 1) // 60))
        else:
            idx = np.array([0, len(q) - 1]) if len(q) > 1 else np.array([0])
        cand.append(q[idx]); owner.append(np.full(len(idx), i)); where.append(idx)
    cand, owner, where = np.vstack(cand), np.concatenate(owner), np.concatenate(where)
    tree = cKDTree(cand)
    used = np.zeros(n, bool)
    pos = np.array([cand[:, 0].min(), cand[:, 1].min()])        # oben links anfangen
    parts = []
    for _ in range(n):
        k, pick = 16, None
        while pick is None:
            _, idx = tree.query(pos, k=min(k, len(cand)))
            for c in np.atleast_1d(idx):
                if not used[owner[c]]:
                    pick = c
                    break
            if pick is None:
                if k >= len(cand):
                    break
                k *= 4
        if pick is None:
            break
        i, w = owner[pick], where[pick]
        q = strokes[i]
        if closed[i]:
            body = q[:-1]
            q = np.vstack([body[w:], body[:w], body[w:w + 1]])     # an der Einstiegsstelle beginnen und enden
        elif w != 0:
            q = q[::-1]
        used[i] = True
        parts.append(q)
        pos = q[-1]
    # 2-opt auf der Reihenfolge: Abschnitte umkehren, wenn die Verbindungen dadurch kürzer werden
    t_end = time.time() + time_limit
    m = len(parts)
    improved = True
    while improved and time.time() < t_end and m > 3:
        improved = False
        Hh = np.array([p[0] for p in parts]); T = np.array([p[-1] for p in parts])
        for i in range(m - 2):
            j = np.arange(i + 1, m - 1)
            old = np.linalg.norm(T[i] - Hh[i + 1]) + np.linalg.norm(T[j] - Hh[j + 1], axis=1)
            new = np.linalg.norm(T[i] - T[j], axis=1) + np.linalg.norm(Hh[i + 1] - Hh[j + 1], axis=1)
            g = old - new
            jj = int(np.argmax(g))
            if g[jj] > 1e-6:
                j = int(j[jj])
                parts[i + 1:j + 1] = [p[::-1] for p in parts[i + 1:j + 1][::-1]]
                Hh[i + 1:j + 1], T[i + 1:j + 1] = T[i + 1:j + 1][::-1].copy(), Hh[i + 1:j + 1][::-1].copy()
                improved = True
            if time.time() > t_end:
                break
    parts = _or_opt(parts, t_end + time_limit)
    return parts if return_parts else np.vstack(parts)


def route_jumps(parts, pen: float, min_jump: float = None, retrace_cost: float = 0.08):
    """Verbindungssprünge möglichst AUF bereits gezeichneten Linien führen (unsichtbar, da dort ohnehin Tinte ist).
    Graph: Punkte aller Striche; Kanten entlang der Striche sind billig (nur Zeit), kurze Hüpfer zwischen
    benachbarten Strichen kosten ihre Länge (sichtbare Tinte). Kürzester Weg per Dijkstra statt gerader Linie."""
    from scipy.sparse import coo_matrix
    from scipy.sparse.csgraph import dijkstra
    if len(parts) < 2:
        return parts
    min_jump = min_jump or 6 * pen
    step = max(1, int(round(pen / 2)))
    sub = [q[::step] if len(q) > 2 else q for q in parts]
    sub = [np.vstack([q, p[-1:]]) if np.linalg.norm(q[-1] - p[-1]) > 1e-6 else q for q, p in zip(sub, parts)]
    pts = np.vstack(sub)
    offs = np.cumsum([0] + [len(q) for q in sub])
    rows, cols, w = [], [], []
    for k in range(len(sub)):
        a = np.arange(offs[k], offs[k + 1] - 1)
        d = np.linalg.norm(pts[a + 1] - pts[a], axis=1)
        rows += [a, a + 1]; cols += [a + 1, a]; w += [d * retrace_cost, d * retrace_cost]
    tree = cKDTree(pts)
    pairs = tree.query_pairs(r=6 * pen, output_type="ndarray")      # kurze Hüpfer zwischen benachbarten Strichen
    if len(pairs):
        d = np.linalg.norm(pts[pairs[:, 0]] - pts[pairs[:, 1]], axis=1)
        vis = np.maximum(d - pen, 0) + 0.05 * d                       # Hüpfer unter Stiftbreite sind praktisch unsichtbar
        rows += [pairs[:, 0], pairs[:, 1]]; cols += [pairs[:, 1], pairs[:, 0]]; w += [vis, vis]
    rows, cols, w = np.concatenate(rows), np.concatenate(cols), np.concatenate(w) + 1e-6
    G = coo_matrix((w, (rows, cols)), shape=(len(pts), len(pts))).tocsr()
    out = [parts[0]]
    for k in range(len(parts) - 1):
        a_pt, b_pt = parts[k][-1], parts[k + 1][0]
        direct = float(np.linalg.norm(b_pt - a_pt))
        if direct >= min_jump:
            ia, ib = offs[k + 1] - 1, offs[k + 1]                       # letzter Punkt von k, erster von k+1
            dist, pred = dijkstra(G, indices=ia, return_predecessors=True, limit=direct)
            if np.isfinite(dist[ib]) and dist[ib] < direct * 0.9:
                path, j = [], ib
                while j != ia and j >= 0:
                    path.append(j); j = pred[j]
                if j == ia:
                    route = pts[path[::-1][:-1]]
                    if len(route):
                        out.append(route)
        out.append(parts[k + 1])
    return out


def connector_length(parts):
    return float(sum(np.linalg.norm(parts[i][-1] - parts[i + 1][0]) for i in range(len(parts) - 1)))


def _or_opt(parts, t_end):
    """Or-opt: einzelne Striche herausnehmen und dort (ggf. umgedreht) einsetzen, wo die Verbindungen am
    kürzesten werden – im Wechsel mit 2-opt, bis sich nichts mehr verbessert oder die Zeit um ist."""
    parts = list(parts)
    for _ in range(30):
        if time.time() > t_end or len(parts) < 4:
            break
        changed = 0
        i = 1
        while i < len(parts) - 1 and time.time() < t_end:
            m = len(parts)
            Hh = np.array([p[0] for p in parts]); T = np.array([p[-1] for p in parts])
            # Gewinn durch Herausnehmen von i: Verbindung (i-1 -> i) und (i -> i+1) ersetzen durch (i-1 -> i+1)
            remove = (np.linalg.norm(T[i - 1] - Hh[i]) + np.linalg.norm(T[i] - Hh[i + 1]) - np.linalg.norm(T[i - 1] - Hh[i + 1]))
            # Einsetzen zwischen j und j+1 (j != i-1, i): Kosten in beiden Richtungen
            j = np.array([k for k in range(m - 1) if k not in (i - 1, i)])
            if not len(j):
                break
            base = np.linalg.norm(T[j] - Hh[j + 1], axis=1)
            fwd = np.linalg.norm(T[j] - Hh[i], axis=1) + np.linalg.norm(T[i] - Hh[j + 1], axis=1) - base
            rev = np.linalg.norm(T[j] - T[i], axis=1) + np.linalg.norm(Hh[i] - Hh[j + 1], axis=1) - base
            best_f, best_r = int(np.argmin(fwd)), int(np.argmin(rev))
            use_rev = rev[best_r] < fwd[best_f]
            cost = rev[best_r] if use_rev else fwd[best_f]
            if remove - cost > 1e-6:
                jj = int(j[best_r if use_rev else best_f])
                stroke = parts.pop(i)
                if use_rev:
                    stroke = stroke[::-1]
                parts.insert(jj + 1 if jj < i else jj, stroke)
                changed += 1
            i += 1
        if not changed:
            break
    return parts


def tone_strokes(tpts: np.ndarray, max_jump: float):
    """Schattierungs-Punkte -> kurze Kritzel-Striche (Rundreise, an langen Sprüngen aufgetrennt)."""
    if len(tpts) < 3:
        return [tpts] if len(tpts) else []
    path = tsp_path(tpts, time_limit=2.0)
    seg = np.linalg.norm(np.diff(path, axis=0), axis=1)
    cuts = np.nonzero(seg > max_jump)[0]
    return [q for q in np.split(path, cuts + 1) if len(q)]


def orientation_field(gray: np.ndarray, sigma: float):
    """Richtung der Bildstrukturen (Strukturtensor): entlang von Haarsträhnen, Falten, Konturen.
    Wo das Bild keine klare Richtung hat, wird zu einer ruhigen 45°-Schraffur übergeblendet."""
    g = cv2.GaussianBlur(gray.astype(np.float32) / 255, (0, 0), 1.0)
    gx = cv2.Sobel(g, cv2.CV_32F, 1, 0, ksize=3)
    gy = cv2.Sobel(g, cv2.CV_32F, 0, 1, ksize=3)
    jxx = cv2.GaussianBlur(gx * gx, (0, 0), sigma)
    jyy = cv2.GaussianBlur(gy * gy, (0, 0), sigma)
    jxy = cv2.GaussianBlur(gx * gy, (0, 0), sigma)
    theta = 0.5 * np.arctan2(2 * jxy, jxx - jyy)              # Richtung des Gradienten
    tx, ty = -np.sin(theta), np.cos(theta)                       # quer dazu = entlang der Struktur
    coh = np.sqrt((jxx - jyy) ** 2 + 4 * jxy ** 2) / (jxx + jyy + 1e-6)
    coh = np.clip(coh * 1.6, 0, 1)
    dx, dy = np.float32(0.7071), np.float32(-0.7071)             # Standard-Schraffur
    flip = (tx * dx + ty * dy) < 0
    tx, ty = np.where(flip, -tx, tx), np.where(flip, -ty, ty)
    tx, ty = coh * tx + (1 - coh) * dx, coh * ty + (1 - coh) * dy
    n = np.sqrt(tx * tx + ty * ty) + 1e-6
    return tx / n, ty / n


def flow_strokes(field, dens: np.ndarray, d_min: float, d_max: float, sc: float, seed: int = 0,
                 max_len: float = 90, max_seeds: int = 6000):
    """Gleichmäßig verteilte Striche entlang der Bildstruktur (nach Jobard & Lefer): dicht, wo es dunkel ist,
    weit auseinander, wo es hell ist. Haare werden zu Strähnen, Schatten zu Schraffur."""
    H, W = dens.shape
    tx, ty = field
    cell = max(1.0, d_min)
    grid = {}

    def sep(x, y):
        # Strichabstand ~ 1/sqrt(Dunkelheit): dann entspricht der Grauton auf dem Papier dem Foto
        return min(d_max, d_min / math.sqrt(max(float(dens[int(y), int(x)]), 1e-3)))

    def free(x, y, r):
        cx, cy = int(x // cell), int(y // cell)
        k = int(np.ceil(r / cell))
        r2 = r * r
        for gx in range(cx - k, cx + k + 1):
            for gy in range(cy - k, cy + k + 1):
                for (px, py) in grid.get((gx, gy), ()):
                    if (px - x) ** 2 + (py - y) ** 2 < r2:
                        return False
        return True

    def trace(x, y, sgn):
        pts = []
        px, py = 0.0, 0.0
        step = 1.0 * sc
        steps = int(max_len * sc / step)
        for _ in range(steps):
            ix, iy = int(x), int(y)
            if not (0 <= ix < W and 0 <= iy < H) or dens[iy, ix] < 0.04:
                break
            vx, vy = tx[iy, ix] * sgn, ty[iy, ix] * sgn
            if pts and vx * px + vy * py < 0:                        # Richtung beibehalten (Feld ist ±)
                vx, vy = -vx, -vy
            if pts and not free(x, y, 0.55 * sep(x, y)):
                break
            pts.append((x, y))
            px, py = vx, vy
            x, y = x + vx * step, y + vy * step
        return pts

    rng = np.random.default_rng(seed)
    ys, xs = np.nonzero(dens >= 0.06)
    if not len(xs):
        return []
    w = dens[ys, xs].astype(np.float64)
    k = min(max_seeds, len(xs))
    idx = rng.choice(len(xs), size=k, replace=False, p=w / w.sum())
    idx = idx[np.argsort(-w[idx])]                                  # dunkelste Stellen zuerst
    strokes = []
    for i in idx:
        x, y = xs[i] + 0.5, ys[i] + 0.5
        if not free(x, y, sep(x, y)):
            continue
        fwd = trace(x, y, 1.0)
        bwd = trace(x, y, -1.0)
        line = bwd[::-1] + fwd[1:]
        if len(line) < 2:
            continue
        arr = np.asarray(line, np.float64)
        if vision.poly_len(arr) < 3 * d_min:
            continue
        arr = arr[::max(1, int(2 * sc))] if len(arr) > 4 else arr   # weniger Punkte = weniger Plotter-Befehle
        if np.linalg.norm(arr[-1] - line[-1]) > 0.1:
            arr = np.vstack([arr, line[-1]])
        strokes.append(arr)
        for (qx, qy) in line[::2]:
            grid.setdefault((int(qx // cell), int(qy // cell)), []).append((qx, qy))
    return strokes


def iris_from_photo(gray, center, span, pen):
    """Sucht an einem YuNet-Augenpunkt einen kompakten dunklen Kern hinter dem Brillenglas."""
    x, y = center
    half_w, half_h = 0.19 * span, 0.115 * span
    x0, y0 = max(0, int(x - half_w)), max(0, int(y - half_h))
    patch = gray[y0:int(y + half_h) + 1, x0:int(x + half_w) + 1]
    if min(patch.shape) < 5 or span < 5 * pen:
        return None
    low, high = np.percentile(patch, [10, 80])
    if high - low < 25:
        return None
    mask = (patch < low + 0.29 * (high - low)).astype(np.uint8)
    # Dünne Lider bzw. Brillenränder haben nur wenig zusammenhängende dunkle Fläche.
    mask[[0, -1], :] = 0
    mask[:, [0, -1]] = 0
    radius = cv2.distanceTransform(mask, cv2.DIST_L2, 5)
    yy, xx = np.ogrid[:patch.shape[0], :patch.shape[1]]
    distance = ((xx + x0 - x) / half_w) ** 2 + ((yy + y0 - y) / half_h) ** 2
    iy, ix = np.unravel_index(np.argmax(radius * np.exp(-2 * distance)), radius.shape)
    core = float(radius[iy, ix])
    if core < max(0.55 * pen, 0.026 * span) or distance[iy, ix] > 0.7:
        return None
    # Kurzer Strich mit runden Kappen: ein dunkles Zentrum in tatsächlicher Stiftbreite.
    dx = max(0.15 * pen, min(core, 0.065 * span) - pen / 2)
    return np.array([[x0 + ix - dx, y0 + iy], [x0 + ix + dx, y0 + iy]])


def pupil_strokes(gray: np.ndarray, labels: np.ndarray, sc: float, pen: float = 1.0, eyes=None):
    """Pupille/Iris in jedem Auge als kleine Spirale – macht den Blick lebendig."""
    out = []
    g = cv2.GaussianBlur(gray, (0, 0), 1.5 * sc)
    for cls in (LEYE, REYE):
        m = (labels == cls).astype(np.uint8)
        n, lab, stats, _ = cv2.connectedComponentsWithStats(m)
        for j in range(1, n):
            x, y, w, h, area = stats[j]
            if area < 25 * sc * sc:
                continue
            sub = np.where(lab[y:y + h, x:x + w] == j, g[y:y + h, x:x + w], 255)
            iy, ix = np.unravel_index(np.argmin(sub), sub.shape)
            cx, cy = x + ix, y + iy
            r = max(1.3 * pen, min(w, h) * 0.3)
            turns = 1.0 + min(1.5, r / (1.6 * pen) - 1) if r > 1.6 * pen else 1.0   # nur so viele Windungen, wie der Stift Platz hat
            t = np.linspace(0, turns * 2 * np.pi, 30)
            rr = r * (1 - t / t[-1] * 0.8)
            out.append(np.stack([cx + rr * np.cos(t), cy + rr * np.sin(t)], 1))
    if eyes is not None:
        span = np.linalg.norm(eyes[0] - eyes[1])
        for eye in eyes:
            if any(np.linalg.norm(p.mean(axis=0) - eye) < 0.22 * span for p in out):
                continue
            pupil = iris_from_photo(gray, eye, span, pen)
            if pupil is not None:
                out.append(pupil)
    return out


def smooth_path(p: np.ndarray, passes: int = 1) -> np.ndarray:
    """Zackigkeit wegnehmen, ohne neue Punkte (Plotter-Befehle) zu erzeugen."""
    for _ in range(passes):
        q = p.copy()
        q[1:-1] = 0.25 * p[:-2] + 0.5 * p[1:-1] + 0.25 * p[2:]
        p = q
    return p


# --------------------------------------------------------------------------- Gesamt

def render_preview(path: np.ndarray, W: int, H: int, scale: int = 2, width: float = 2.6):
    """Vorschau in echter Stiftbreite (width = Stiftbreite in Pixeln der Arbeitsauflösung)."""
    return render_strokes([path], W, H, scale, width)


def render_strokes(strokes, W, H, scale=2, width=2.6):
    img = np.full((H * scale, W * scale, 3), 255, np.uint8)
    contours = [np.round(p * scale * 16).astype(np.int32).reshape(-1, 1, 2) for p in strokes]
    cv2.polylines(img, contours, False, (51, 36, 29), max(1, round(width * scale)), cv2.LINE_AA, shift=4)
    return img


def make(img: np.ndarray, device, counts=(1500,), face_crop=True, remove_bg=True, gamma=2.5, edge=1.0,
         smooth=0, iters=30, seed=0, aspect=0.8, cut=0.4, face_weight=0.97, style="features",
         pen_mm=0.5, height_mm=87.0, hatch=True, route=True, width_mm=None,
         refine=False, refine_iters=3000, refine_seconds=15.0, max_plot_min=None, plotter=None):
    """refine (nur Stil „penlift“): Verbesserungsschleife nach dem Entwurf (siehe refine.py), begrenzt durch
    refine_iters Versuche bzw. refine_seconds Sekunden; max_plot_min = Plotzeit-Limit in Minuten
    (None = nicht länger als der Entwurf); plotter = Einstellungen der App für die Zeitschätzung."""
    t = {}
    t0 = time.time()
    face_box = None
    eyes = None
    if face_crop:
        faces = detect_faces(img)
        img, face_box = portrait_crop(img, aspect, faces)
        if faces and style == "penlift":
            face = faces[0]
            offset = np.asarray(face_box[:2]) - face["box"][:2]
            eyes = np.asarray(face["landmarks"][:2]) + offset
    found = face_box is not None
    t["crop"] = time.time() - t0
    t0 = time.time()
    mask = person_mask(img, device) if remove_bg else None
    t["segment"] = time.time() - t0
    t0 = time.time()
    # „features“: Gesichtszonen + Konturen (braucht ein erkanntes Gesicht), sonst klassisches Stippling
    penlift = style == "penlift"
    if penlift and face_crop and not found:
        raise ValueError("Kein Gesicht erkannt. Bitte ein Foto mit gut sichtbarem Gesicht wählen.")
    use_features = penlift or (style == "features" and found)
    if use_features:
        s = 768 / max(img.shape[:2])          # Qualität vor Tempo: höhere Arbeitsauflösung
        small = cv2.resize(img, (max(8, round(img.shape[1] * s)), max(8, round(img.shape[0] * s))), interpolation=cv2.INTER_AREA)
        labels = face_parse(small, device)
        pm = cv2.resize(mask, (small.shape[1], small.shape[0])) if mask is not None else None
        t["parse"] = time.time() - t0
        dens = None
    else:
        dens, small = density_map(img, device, mask, gamma=gamma, edge=edge, cut=cut, face_box=face_box, face_weight=face_weight)
    t["density"] = time.time() - t0
    H, W = small.shape[:2]
    mm_per_pixel = height_mm / H
    if width_mm is not None:
        if not math.isfinite(height_mm) or height_mm < 1:
            raise ValueError("Das Porträtfeld ist zu klein. Bitte Kartengröße und Rand prüfen.")
        mm_per_pixel = min(width_mm / W, mm_per_pixel)
    pen_px = pen_mm / mm_per_pixel
    if use_features:
        contour_start = time.perf_counter()
        if eyes is not None:
            eyes *= [W / img.shape[1], H / img.shape[0]]
        lab, groups = prepare_contours(small, labels, pm, device, edge, pen_px, penlift, eyes)
        flow_field = orientation_field(vision.to_gray(small), 3.0 * max(H, W) / 512) if hatch else None
        t["contours"] = time.perf_counter() - contour_start
    refine_target = None
    if refine and penlift:
        import refine as refine_mod      # nur bei Bedarf laden: der bisherige Weg bleibt unverändert
        t0 = time.perf_counter()
        refine_target = refine_mod.build_target(small, lab, pen_px, eyes)
        t["refine_target"] = time.perf_counter() - t0
    variants = []
    for n in counts:
        t0 = time.time()
        if use_features:
            strokes, tpts, dens = feature_points(small, lab, groups, device, int(n), seed=seed, iters=iters,
                                                 pen_px=pen_px, hatch=hatch, penlift=penlift, flow_field=flow_field, eyes=eyes)
        else:
            pts = stipple(dens, int(n), device, iters=iters, seed=seed)
        ts = time.time() - t0
        t0 = time.time()
        if use_features:
            sc = max(H, W) / 512
            tone = tpts if isinstance(tpts, list) else tone_strokes(tpts, 14 * sc)     # Flow-Striche oder Kritzel
            drawn = [smooth_path(q, 1) for q in strokes] + [smooth_path(q, 2) for q in tone]
            refine_info = None
            if refine_target is not None:
                # Augen, Mund und Brauen bleiben wie im Entwurf, im Gesicht wird nur leicht verschoben (refine.classify)
                kinds = refine_mod.classify(drawn, len(strokes), refine_target)
                pp = refine_mod.plotplan
                scale = pp.card_transform(W, H, pp.settings(plotter), (plotter or {}).get("box"))[0]
                drawn, _, refine_info = refine_mod.refine(
                    drawn, kinds, refine_target, scale, plotter=plotter,
                    max_ms=max_plot_min * 60000 if max_plot_min else None,
                    iters=int(refine_iters), seconds=float(refine_seconds), seed=seed, flow_field=flow_field)
            # Reihenfolge (nach der Schleife erneut) optimieren
            parts = order_strokes(drawn, time_limit=8.0, return_parts=True)
            if refine_info is not None:
                # Geschlossene Konturen beginnen danach an anderer Stelle; das ändert die Leerfahrten etwas.
                # Passt das nicht mehr ins Plotzeit-Limit, die von der Schleife geprüfte Fassung nehmen
                # (die App optimiert die Reihenfolge beim Plotten ohnehin selbst).
                ms = pp.plan([p for p in parts if len(p) >= 2], W, H, plotter)["ms"]
                if ms > refine_info["budget_ms"] + 0.5:
                    parts = drawn
                    ms = pp.plan(drawn, W, H, plotter)["ms"]
                refine_info["plot_ms_after"] = round(ms)
            if not len(parts):
                raise ValueError("Keine Zeichenstriche gefunden. Bitte ein anderes Foto versuchen.")
            if penlift:
                paths = [p for p in parts if len(p) >= 2]
            else:
                if route:
                    parts = route_jumps(parts, pen_px)
                paths = [np.vstack(parts)]
        else:
            paths = [smooth_path(tsp_path(pts), 1)]
        if smooth:
            paths = [chaikin(p, int(smooth)) for p in paths]
        tt = time.time() - t0
        if not paths:
            raise ValueError("Keine Zeichenstriche gefunden. Bitte ein anderes Foto versuchen.")
        e = np.concatenate([np.linalg.norm(np.diff(p, axis=0), axis=1) for p in paths])
        length = float(e.sum())
        jumps = e[e > 6 * pen_px]
        variants.append({"points": int(n), "pen_lift": penlift, "polys": [np.round(p, 2).tolist() for p in paths], "length_px": round(length, 1),
                         "jumps": int(len(jumps)), "jump_px": round(float(jumps.sum()), 1), "pen_px": round(pen_px, 3),
                         "t_stipple": round(ts, 2), "t_tsp": round(tt, 2),
                         "preview": vision.encode_image(render_strokes(paths, W, H, width=pen_px), "png", max_dim=900)})
        if use_features and refine_info is not None:
            variants[-1]["refine"] = refine_info
    dens_img = (255 - dens * 255).astype(np.uint8)
    return {
        "variants": variants, "w": W, "h": H, "face": found, "timings": {k: round(v, 2) for k, v in t.items()},
        "photo": vision.encode_image(small, "jpg", 88, 900),
        "density": vision.encode_image(cv2.cvtColor(dens_img, cv2.COLOR_GRAY2BGR), "jpg", 85, 600),
    }
