"""Verbesserungsschleife für das Porträt mit Stiftheben (optional, Standard: aus).

Der Entwurf aus oneline.make wird mit der echten Stiftbreite gerastert und mit dem Foto verglichen.
Danach werden einzelne Striche leicht verschoben, geglättet, gekürzt, verlängert, entfernt oder Schraffur
ergänzt. Jede Änderung wird nur im betroffenen Bildausschnitt neu bewertet (inkrementell) und nach
Simulated Annealing angenommen; behalten wird die beste Variante, die in die Plotzeit passt.

Warum ableitungsfrei statt differenzierbarem Weich-Rasterer: Entfernen/Kürzen von Strichen, Stifthebungen
und die Plotzeit sind diskret, und ein Weich-Rasterer müsste auf der CPU bei jedem Schritt das ganze Bild
neu rechnen. Lokale Änderungen mit Ausschnitt-Bewertung schaffen einige hundert Versuche pro Sekunde und
brauchen nur numpy und OpenCV.

Bewertung (kleiner = besser), überall mit der Gewichtungskarte w aus den Gesichtszonen (Augen und Mund stark):
  * Tonwert auf zwei Unschärfe-Stufen (3 und 6 Stiftbreiten): ganze Zeichnung gegen den Fototon je Zone.
    Die Tonvorlage wird so skaliert, dass sie so viel Tinte verlangt, wie der Entwurf hat (calibrate):
    Schatten werden umverteilt, das Bild wird nicht dunkler.
  * Strafe für zu dunkle Flächen (auf 3 Stiftbreiten mehr als 5 % dunkler als die Vorlage)
  * Strafe für Tinte auf Tinte: Striche, die sich in Stiftbreite (+25 % Reserve) berühren oder überlagern
Diese drei Teile liefert evaluate() für jede fertige Zeichnung (auch für den Vergleich der Varianten).
Für die Suche kommen dazu:
  * Struktur: Die Konturen (alles außer Schraffur) werden auf 1 Stiftbreite Unschärfe mit den Konturen des
    Entwurfs verglichen. Diese stammen aus Gesichtszonen und KI-Linienkarte des Fotos. Augen, Mund und
    Proportionen dürfen sich dadurch kaum ändern, Details nicht einfach wegfallen.
  * Plotzeit über dem Limit (Schätzung wie in der App, siehe plotplan.py)
"""
import math
import time

import cv2
import numpy as np
from scipy.spatial import cKDTree

import oneline
import plotplan
import vision

SIGMAS = (3.0, 6.0)              # Tonwert-Stufen in Stiftbreiten: Formen, große Flächen
SCALE_W = (1.0, 1.0)
DARK_K, DARK_MARGIN, DARK_W = 0, 0.05, 4.0   # zu dunkel: auf der feineren Stufe, ab 5 % über der Vorlage
STRUCT_SIGMA, STRUCT_W = 1.0, 4.0            # Struktur: Konturen gegen den Entwurf
MERGE_W = 0.15                   # je Pixel Überlappung (gewichtet): zwei ganz verschmolzene Striche kosten so viel
                                 # wie ein Strich an falscher Stelle im Tonwert
FOOT = 1.25                      # Mindestabstand der Striche: Stiftbreite + 25 % (Tinte verläuft)
TONE_MAX = 0.55                  # dunkelste Stelle der Vorlage = 55 % Tintenbedeckung (Schraffur in ~1,6 Stiftbreiten)
TIME_W = 5.0                     # 1 % über der Plotzeit kostet 5 % des Anfangsfehlers

B = oneline
# Wie dunkel jede Zone in der Zeichnung werden darf (Vorlage = Fototon × Zonenfaktor)
ZONE_TONE = np.zeros(19, np.float32)
ZONE_TONE[[B.SKIN, B.NOSE, B.LEYE, B.REYE, B.LBROW, B.RBROW, B.LEAR, B.REAR, B.MOUTH, B.ULIP, B.LLIP,
           B.HAIR, B.HAT, B.GLASSES, B.NECK, B.CLOTH, B.EARRING, B.NECKLACE]] = \
    [0.45, 0.5, 1.0, 1.0, 1.0, 1.0, 0.45, 0.45, 0.9, 0.9, 0.9, 1.0, 1.0, 0.9, 0.45, 0.15, 0.3, 0.3]
# Gewicht im Vergleich: Hintergrund wenig, Gesicht mehr, Augen und Mund am meisten
ZONE_W = np.full(19, 0.6, np.float32)
ZONE_W[B.BG] = 0.25
ZONE_W[[B.SKIN, B.NOSE, B.LEAR, B.REAR]] = 1.0
ZONE_W[[B.LBROW, B.RBROW]] = 3.0
EYE_W, MOUTH_W = 8.0, 6.0
# Neue Schraffur nur in Haaren und am Hals: Jeder zusätzliche Strich auf der Haut liest sich wie eine Falte und
# verändert die Person (mit der Gesichtserkennung messbar), auf Kleidung zerfallen Falten sonst in kurze Kritzel.
HATCH_ZONES = [B.HAIR, B.HAT, B.NECK]
FACE_ZONES = [B.SKIN, B.NOSE, B.LEYE, B.REYE, B.LBROW, B.RBROW, B.MOUTH, B.ULIP, B.LLIP, B.GLASSES]
LINE_KINDS = ("line", "detail", "fixed")


# --------------------------------------------------------------------------- Vorlage

def build_target(small, lab, pen_px, eyes=None):
    """Tonvorlage (Fototon je Zone, 0..1 Tinte), Gewichte w, Augen/Mund-Maske und erlaubte Schraffur-Zonen.
    Vor dem Vergleich mit calibrate() auf die Tintenmenge des Entwurfs bringen."""
    person = lab != B.BG
    gray = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8, 8)).apply(vision.to_gray(small))
    g = gray.astype(np.float32) / 255
    lo = np.percentile(g[person], 2) if person.any() else 0
    hi = np.percentile(g, 99)
    g = np.clip((g - lo) / max(hi - lo, 1e-3), 0, 1)
    tone = np.clip((1 - g - 0.12) / 0.88, 0, 1) ** 1.3 * TONE_MAX * ZONE_TONE[lab] * person
    grow = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (int(3 * pen_px) | 1,) * 2)
    eye = np.isin(lab, [B.LEYE, B.REYE]).astype(np.uint8)
    if eyes is not None:
        span = float(np.linalg.norm(eyes[0] - eyes[1]))
        axes = (max(1, round(0.23 * span)), max(1, round(0.13 * span)))
        for c in eyes:
            cv2.ellipse(eye, tuple(np.rint(c).astype(int)), axes, 0, 0, 360, 1, -1)
    eye = cv2.dilate(eye, grow) > 0
    mouth = cv2.dilate(np.isin(lab, [B.MOUTH, B.ULIP, B.LLIP]).astype(np.uint8), grow) > 0
    brow = cv2.dilate(np.isin(lab, [B.LBROW, B.RBROW]).astype(np.uint8), grow) > 0
    w = ZONE_W[lab].copy()
    w[mouth] = MOUTH_W
    w[eye] = EYE_W
    return {"T": tone.astype(np.float32), "tone": tone.astype(np.float32), "w": w.astype(np.float32),
            "feat": eye | mouth, "eye": eye, "keep": eye | mouth | brow, "face": np.isin(lab, FACE_ZONES),
            "hatch_ok": np.isin(lab, HATCH_ZONES) & ~eye & ~mouth,
            "pen": float(pen_px), "gray": vision.to_gray(small), "tone_scale": 1.0}


def classify(strokes, n_lines, target):
    """Strichart für die Schleife. strokes: erst n_lines Konturen/Details, danach Schraffur.
    fixed:  überwiegend in Augen, Mund oder Brauen (bleibt wie im Entwurf)
    line:   geschlossene oder lange Konturen und alle Striche im Gesicht (nur leicht verschieben/glätten,
            die Falten und Schatten im Gesicht tragen die Ähnlichkeit)
    detail: kurze Detailstriche außerhalb des Gesichts (auch kürzen/entfernen)
    hatch:  Schraffur außerhalb des Gesichts (alles, auch neue Striche)"""
    H, W = target["w"].shape
    pen = target["pen"]

    def share(mask, q):
        return mask[np.clip(q[:, 1].astype(int), 0, H - 1), np.clip(q[:, 0].astype(int), 0, W - 1)].mean()
    kinds = []
    for j, q in enumerate(strokes):
        q = np.asarray(q, np.float64)
        if share(target["keep"], q) >= 0.5:
            kinds.append("fixed")
        elif share(target["face"], q) >= 0.5:
            kinds.append("line")
        elif j >= n_lines:
            kinds.append("hatch")
        elif np.linalg.norm(q[0] - q[-1]) < 1.5 or vision.poly_len(q) >= 15 * pen:
            kinds.append("line")
        else:
            kinds.append("detail")
    return kinds


def _ink(strokes, pen, shape):
    S = np.zeros(shape, np.float32)
    for q in strokes:
        r = raster_stroke(q, pen, shape) if len(q) >= 2 else None
        if r is not None:
            S[r[0]:r[1], r[2]:r[3]] += r[4]
    return S


def calibrate(target, strokes):
    """Tonvorlage so skalieren, dass sie insgesamt so viel Tinte verlangt, wie der Entwurf hat
    (je Pixel höchstens volle Bedeckung). Helle Fotos bekommen so eine kräftigere, dunkle eine hellere Vorlage."""
    T0, w = target["tone"], target["w"]
    ink = float((w * np.minimum(_ink(strokes, target["pen"], T0.shape), 1)).sum())

    def need(k):
        return float((w * np.minimum(k * T0, 1)).sum())
    lo, hi = 0.0, 10.0
    if need(hi) <= ink:
        lo = hi
    else:
        for _ in range(40):                  # größtes k, das nicht mehr Tinte verlangt als der Entwurf hat
            mid = (lo + hi) / 2
            lo, hi = (lo, mid) if need(mid) > ink else (mid, hi)
    out = dict(target)
    out["T"] = np.minimum(lo * T0, 1).astype(np.float32)
    out["tone_scale"] = lo
    return out


# --------------------------------------------------------------------------- Rastern in Stiftbreite

def raster_stroke(q, pen, shape):
    """Strich in echter Stiftbreite: Bedeckung (0..1, 2-fach überabgetastet, wie render_strokes)
    und Fußabdruck mit Reserve (für die Überlappung)."""
    H, W = shape
    q = np.asarray(q, np.float64)
    pad = pen * FOOT / 2 + 2
    x0, y0 = max(0, int(math.floor(q[:, 0].min() - pad))), max(0, int(math.floor(q[:, 1].min() - pad)))
    x1, y1 = min(W, int(math.ceil(q[:, 0].max() + pad)) + 1), min(H, int(math.ceil(q[:, 1].max() + pad)) + 1)
    if x1 <= x0 or y1 <= y0:
        return None
    h, w = y1 - y0, x1 - x0
    rel = q - (x0, y0)
    big = np.zeros((h * 2, w * 2), np.uint8)
    cv2.polylines(big, [np.round(rel * 32).astype(np.int32).reshape(-1, 1, 2)], False, 255,
                  max(1, round(pen * 2)), cv2.LINE_AA, shift=4)
    cov = cv2.resize(big, (w, h), interpolation=cv2.INTER_AREA).astype(np.float32) / 255
    foot = np.zeros((h, w), np.uint8)
    cv2.polylines(foot, [np.round(rel * 16).astype(np.int32).reshape(-1, 1, 2)], False, 1,
                  max(1, round(pen * FOOT)), cv2.LINE_8, shift=4)
    return (y0, y1, x0, x1, cov, foot)


def self_overlap(q, pen, w):
    """Überlappung eines Strichs mit sich selbst (Schleifen, Haarnadeln, nachgefahrene Stücke), gewichtete Fläche:
    Messpunkte, die näher als die Stiftbreite (+ Reserve) beieinander liegen, entlang des Strichs aber weit getrennt sind."""
    fw = pen * FOOT
    h = pen / 3
    s = oneline._resample_poly(np.asarray(q, np.float64), h, keep_ends=True)
    if len(s) < 4:
        return 0.0
    pairs = cKDTree(s).query_pairs(fw, output_type="ndarray")
    if not len(pairs):
        return 0.0
    idx = np.unique(pairs[np.abs(pairs[:, 0] - pairs[:, 1]) * h > 2 * fw].ravel())
    if not len(idx):
        return 0.0
    H, W = w.shape
    xi = np.clip(s[idx, 0].astype(int), 0, W - 1)
    yi = np.clip(s[idx, 1].astype(int), 0, H - 1)
    return float(w[yi, xi].sum()) * h * fw * 0.5


def _ksize(s):
    return 2 * int(math.ceil(3 * s)) + 1          # Kern bis 3 Sigma (Rest < 1 %), hält die Ausschnitte klein


def _blur(a, s):
    k = _ksize(s)
    return cv2.GaussianBlur(a, (k, k), s, borderType=cv2.BORDER_REFLECT_101)


# --------------------------------------------------------------------------- Bewertung (vollständig)

def evaluate(paths, target, mask=None):
    """Bewertet fertige Polylinien von Grund auf (für Vergleiche und Tests): Tonwert, zu dunkel, Überlappung.
    Ergebnis je Anteil als mittlerer gewichteter Fehler pro Pixel (kleiner = besser);
    mask: nur diesen Bereich bewerten (z. B. target['feat'] für Augen/Mund)."""
    T, w, pen = target["T"], target["w"], target["pen"]
    H, W = T.shape
    wm = (w if mask is None else w * mask).astype(np.float32)
    S = np.zeros((H, W), np.float32)
    C = np.zeros((H, W), np.int32)
    selfo = 0.0
    for q in paths:
        q = np.asarray(q, np.float64)
        r = raster_stroke(q, pen, (H, W)) if len(q) >= 2 else None
        if r is None:
            continue
        y0, y1, x0, x1, cov, foot = r
        S[y0:y1, x0:x1] += cov
        C[y0:y1, x0:x1] += foot
        selfo += self_overlap(q, pen, wm)
    D = np.minimum(S, 1)
    out = {"tone": 0.0}
    for k, s in enumerate(SIGMAS):
        Bd, Bt = _blur(D, s * pen), _blur(T, s * pen)
        out["tone"] += SCALE_W[k] * float((wm * (Bd - Bt) ** 2).sum())
        if k == DARK_K:
            out["dark"] = DARK_W * float((wm * np.maximum(Bd - Bt - DARK_MARGIN, 0) ** 2).sum())
    out["merge"] = MERGE_W * (float((wm * np.maximum(C - 1, 0)).sum()) + selfo)
    norm = float(wm.sum()) or 1.0
    out = {k: v / norm for k, v in out.items()}
    out["total"] = out["tone"] + out["dark"] + out["merge"]
    return out


# --------------------------------------------------------------------------- Zustand mit inkrementeller Bewertung

class Canvas:
    """Zeichnung mit allen Summen der Bewertung. propose() bewertet eine Änderung nur im betroffenen Ausschnitt
    (Unschärfe ist linear: geänderte Tinte unscharf rechnen genügt), apply() übernimmt sie."""

    def __init__(self, target, strokes, kinds, struct_ref=None):
        self.t = target
        self.T, self.w, self.pen = target["T"], target["w"], target["pen"]
        self.H, self.W = self.T.shape
        self.sig = [s * self.pen for s in SIGMAS] + [STRUCT_SIGMA * self.pen]
        self.pads = [_ksize(s) // 2 + 1 for s in self.sig]
        self.S = np.zeros((self.H, self.W), np.float32)        # Tinte aller Striche
        self.L = np.zeros((self.H, self.W), np.float32)        # Tinte der Konturen (alles außer Schraffur)
        self.C = np.zeros((self.H, self.W), np.int16)          # Fußabdrücke je Pixel
        self.strokes, self.kinds, self.rast, self.selfo = [], [], [], []
        for q, k in zip(strokes, kinds):
            q = np.asarray(q, np.float64)
            r = raster_stroke(q, self.pen, (self.H, self.W)) if len(q) >= 2 else None
            if r is None:
                continue
            self.strokes.append(q); self.kinds.append(k); self.rast.append(r)
            self.selfo.append(self_overlap(q, self.pen, self.w))
            y0, y1, x0, x1, cov, foot = r
            self.S[y0:y1, x0:x1] += cov
            self.C[y0:y1, x0:x1] += foot
            if k in LINE_KINDS:
                self.L[y0:y1, x0:x1] += cov
        # Struktur-Vorlage: Konturen des Entwurfs (beim ersten Aufbau = aktueller Stand)
        self.LR = struct_ref if struct_ref is not None else np.minimum(self.L, 1)
        self.BT = [_blur(self.T, s) for s in self.sig[:-1]] + [_blur(self.LR, self.sig[-1])]
        self.norm = float(self.w.sum()) or 1.0
        self.recompute()

    def recompute(self):
        """Alle Summen neu (auch gegen Rundungsdrift nach vielen Änderungen)."""
        D = np.minimum(self.S, 1)
        self.B = [_blur(D, s) for s in self.sig[:-1]] + [_blur(np.minimum(self.L, 1), self.sig[-1])]
        n = len(SIGMAS)
        self.tone = sum(SCALE_W[k] * float((self.w * (self.B[k] - self.BT[k]) ** 2).sum()) for k in range(n))
        self.dark = DARK_W * float((self.w * np.maximum(self.B[DARK_K] - self.BT[DARK_K] - DARK_MARGIN, 0) ** 2).sum())
        self.struct = STRUCT_W * float((self.w * (self.B[n] - self.BT[n]) ** 2).sum())
        self.merge_px = float((self.w * np.maximum(self.C.astype(np.int32) - 1, 0)).sum())

    def image_loss(self):
        return self.tone + self.dark + MERGE_W * (self.merge_px + sum(self.selfo))

    def loss(self):
        return self.image_loss() + self.struct

    def parts(self):
        n = self.norm
        return {"tone": self.tone / n, "dark": self.dark / n, "merge": MERGE_W * (self.merge_px + sum(self.selfo)) / n,
                "total": self.image_loss() / n, "struct": self.struct / n}

    def propose(self, i, q_new, kind=None):
        """Bewertet: Strich i ersetzen (q_new), entfernen (q_new None) oder neu anlegen (i None, Art kind).
        Liefert (Änderung des Fehlers, Daten für apply) oder None, wenn der neue Strich nicht im Bild liegt."""
        kind = self.kinds[i] if i is not None else kind
        ro = self.rast[i] if i is not None else None
        rn = None
        if q_new is not None:
            rn = raster_stroke(q_new, self.pen, (self.H, self.W))
            if rn is None:
                return None
        bx = [r[:4] for r in (ro, rn) if r is not None]
        y0, y1 = min(b[0] for b in bx), max(b[1] for b in bx)
        x0, x1 = min(b[2] for b in bx), max(b[3] for b in bx)
        is_line = kind in LINE_KINDS
        Sr = self.S[y0:y1, x0:x1].copy()
        Lr = self.L[y0:y1, x0:x1].copy() if is_line else None
        Cr = self.C[y0:y1, x0:x1].astype(np.int32)
        Dold, Lold, Cold = np.minimum(Sr, 1), (np.minimum(Lr, 1) if is_line else None), np.maximum(Cr - 1, 0)
        for r, sgn in ((ro, -1), (rn, 1)):
            if r is None:
                continue
            a, b, c, d, cov, foot = r
            Sr[a - y0:b - y0, c - x0:d - x0] += sgn * cov
            Cr[a - y0:b - y0, c - x0:d - x0] += sgn * foot.astype(np.int32)
            if is_line:
                Lr[a - y0:b - y0, c - x0:d - x0] += sgn * cov
        wr = self.w[y0:y1, x0:x1]
        d_merge = float((wr * (np.maximum(Cr - 1, 0) - Cold)).sum())
        so_new = self_overlap(q_new, self.pen, self.w) if q_new is not None else 0.0
        so_old = self.selfo[i] if i is not None else 0.0
        changes = [np.clip(Sr, 0, 1) - Dold] * len(SIGMAS) + ([np.clip(Lr, 0, 1) - Lold] if is_line else [])
        d_tone = d_dark = d_struct = 0.0
        dB = []
        for k, dD in enumerate(changes):
            s, p = self.sig[k], self.pads[k]
            Y0, Y1, X0, X1 = max(0, y0 - p), min(self.H, y1 + p), max(0, x0 - p), min(self.W, x1 + p)
            buf = np.zeros((Y1 - Y0, X1 - X0), np.float32)
            buf[y0 - Y0:y1 - Y0, x0 - X0:x1 - X0] = dD
            db = _blur(buf, s)
            e = self.B[k][Y0:Y1, X0:X1] - self.BT[k][Y0:Y1, X0:X1]
            wc = self.w[Y0:Y1, X0:X1]
            d = float((wc * db * (2 * e + db)).sum())
            if k < len(SIGMAS):
                d_tone += SCALE_W[k] * d
            else:
                d_struct = STRUCT_W * d
            if k == DARK_K:
                d_dark = DARK_W * float((wc * (np.maximum(e + db - DARK_MARGIN, 0) ** 2 - np.maximum(e - DARK_MARGIN, 0) ** 2)).sum())
            dB.append((Y0, Y1, X0, X1, db))
        delta = d_tone + d_dark + d_struct + MERGE_W * (d_merge + so_new - so_old)
        return delta, {"i": i, "q": q_new, "kind": kind, "rn": rn, "box": (y0, y1, x0, x1), "S": Sr, "L": Lr, "C": Cr,
                       "dB": dB, "d_tone": d_tone, "d_dark": d_dark, "d_struct": d_struct, "d_merge": d_merge, "so": so_new}

    def apply(self, ch):
        y0, y1, x0, x1 = ch["box"]
        self.S[y0:y1, x0:x1] = ch["S"]
        self.C[y0:y1, x0:x1] = ch["C"].astype(np.int16)
        if ch["L"] is not None:
            self.L[y0:y1, x0:x1] = ch["L"]
        for k, (Y0, Y1, X0, X1, db) in enumerate(ch["dB"]):
            self.B[k][Y0:Y1, X0:X1] += db
        self.tone += ch["d_tone"]; self.dark += ch["d_dark"]; self.struct += ch["d_struct"]; self.merge_px += ch["d_merge"]
        i = ch["i"]
        if i is None:
            self.strokes.append(ch["q"]); self.kinds.append(ch["kind"]); self.rast.append(ch["rn"]); self.selfo.append(ch["so"])
        elif ch["q"] is None:
            for lst in (self.strokes, self.kinds, self.rast, self.selfo):
                lst.pop(i)
        else:
            self.strokes[i], self.rast[i], self.selfo[i] = ch["q"], ch["rn"], ch["so"]

    def badness(self):
        """Wie viel Fehler ein Strich in seiner Umgebung verursacht (für die Auswahl der Änderungen)."""
        err = self.w * (np.abs(self.B[DARK_K] - self.BT[DARK_K]) + 0.5 * np.maximum(self.C - 1, 0))
        out = np.empty(len(self.strokes))
        for j, (y0, y1, x0, x1, _, foot) in enumerate(self.rast):
            out[j] = float((err[y0:y1, x0:x1] * foot).sum()) + 1e-3
        return out


# --------------------------------------------------------------------------- Lokale Änderungen

def _arc(q):
    return np.concatenate([[0], np.cumsum(np.linalg.norm(np.diff(q, axis=0), axis=1))])


def _normals(q):
    t = np.gradient(q, axis=0)
    n = np.stack([-t[:, 1], t[:, 0]], 1)
    return n / (np.linalg.norm(n, axis=1, keepdims=True) + 1e-9)


def move_shift(q, rng, mag):
    """Ganzen Strich leicht verschieben."""
    a = rng.uniform(0, 2 * math.pi)
    return q + np.array([math.cos(a), math.sin(a)]) * rng.uniform(0.3, 1.0) * mag


def move_bump(q, rng, mag):
    """Ein Stück des Strichs seitlich verbiegen (weiches Fenster), der Rest bleibt."""
    n = len(q)
    if n < 3:
        return None
    c = int(rng.integers(n))
    hw = int(rng.integers(2, max(3, n // 2) + 1))
    d = np.abs(np.arange(n) - c)
    win = np.where(d < hw, 0.5 * (1 + np.cos(np.pi * d / hw)), 0.0)
    return q + _normals(q) * (rng.uniform(-1, 1) * mag) * win[:, None]


def move_smooth(q):
    """Einmal glätten (Enden bleiben)."""
    return oneline.smooth_path(q, 1) if len(q) >= 3 else None


def trim(q, frac, from_end):
    """Strich um frac seiner Länge kürzen (am Anfang oder am Ende)."""
    if from_end:
        r = trim(q[::-1], frac, False)
        return None if r is None else r[::-1]
    cum = _arc(q)
    cut = cum[-1] * frac
    j = int(np.searchsorted(cum, cut, side="right"))
    if j >= len(q):
        return None
    t = (cut - cum[j - 1]) / max(cum[j] - cum[j - 1], 1e-9)
    return np.vstack([q[j - 1] + t * (q[j] - q[j - 1]), q[j:]])


def move_trim(q, rng, max_frac):
    return trim(q, rng.uniform(0.08, max_frac), bool(rng.integers(2)))


def move_extend(q, rng, step, field):
    """Strich an einem Ende um 10–30 % verlängern, entlang der Bildstruktur (wie die Schraffur selbst)."""
    tx, ty = field
    H, W = tx.shape
    end = bool(rng.integers(2))
    a, b = (q[-1], q[-2]) if end else (q[0], q[1])
    v = (a - b) / (np.linalg.norm(a - b) + 1e-9)
    ext, p = [], a.copy()
    for _ in range(max(1, int(rng.uniform(0.1, 0.3) * vision.poly_len(q) / (2 * step)))):
        ix, iy = int(p[0]), int(p[1])
        if not (0 <= ix < W and 0 <= iy < H):
            break
        f = np.array([tx[iy, ix], ty[iy, ix]])
        v = f if f @ v >= 0 else -f
        p = p + v * 2 * step
        ext.append(p)
    if not ext:
        return None
    ext = np.asarray(ext)
    return np.vstack([q, ext]) if end else np.vstack([ext[::-1], q])


def trace_hatch(cv, field, x, y, max_len, step):
    """Neue Schraffurlinie ab (x, y) entlang des Strukturfelds, solange es dort heller als die Vorlage
    ist und kein anderer Strich näher als die Stiftbreite (+ Reserve) kommt."""
    tx, ty = field
    H, W = cv.H, cv.W
    r = int(math.ceil(cv.pen * FOOT / 2))
    hatch_ok, Bd, Bt = cv.t["hatch_ok"], cv.B[DARK_K], cv.BT[DARK_K]
    out = []
    for sgn in (1.0, -1.0):
        px, py, vx0, vy0 = x, y, 0.0, 0.0
        pts = []
        for _ in range(int(max_len / 2 / step)):
            ix, iy = int(px), int(py)
            if not (r <= ix < W - r and r <= iy < H - r) or not hatch_ok[iy, ix] or Bt[iy, ix] - Bd[iy, ix] < 0.02:
                break
            if cv.C[iy - r:iy + r + 1, ix - r:ix + r + 1].any():
                break
            vx, vy = tx[iy, ix] * sgn, ty[iy, ix] * sgn
            if pts and vx * vx0 + vy * vy0 < 0:
                vx, vy = -vx, -vy
            pts.append((px, py))
            vx0, vy0 = vx, vy
            px, py = px + vx * step, py + vy * step
        out.append(pts)
    line = out[1][::-1] + out[0][1:]
    return np.asarray(line, np.float64) if len(line) >= 2 else None


# Erlaubte Änderungen je Strichart (Wahrscheinlichkeiten). Konturen werden nie gekürzt oder entfernt,
# Augen ("fixed") gar nicht verändert. Neue Schraffur ("add") wird unabhängig davon vorgeschlagen.
MOVES = {
    "hatch": (("shift", .2), ("bump", .15), ("smooth", .1), ("trim", .2), ("extend", .15), ("remove", .2)),
    "detail": (("shift", .25), ("bump", .25), ("smooth", .15), ("trim", .2), ("remove", .15)),
    "line": (("shift", .35), ("bump", .4), ("smooth", .25)),
}
MAG = {"hatch": 0.8, "detail": 0.4, "line": 0.4}       # größte Verschiebung in Stiftbreiten
TRIM = {"hatch": 0.35, "detail": 0.25}                 # größter Anteil, der auf einmal gekürzt wird
P_ADD = 0.12
MIN_ADD = 5.0                    # neue Schraffur mindestens 5 Stiftbreiten lang (kürzere wirken wie Krümel)
T_START = 0.3                    # Starttemperatur als Anteil der typischen Änderung (fällt bis zum Ende auf 1/1000)


def make_move(q, kind, name, rng, pen, step, field):
    """Neue Form eines Strichs: Array, None (= entfernen) oder False (Änderung nicht möglich)."""
    if name == "remove":
        return None
    if name == "shift":
        new = move_shift(q, rng, MAG[kind] * pen)
    elif name == "bump":
        new = move_bump(q, rng, MAG[kind] * pen)
    elif name == "smooth":
        new = move_smooth(q)
    elif name == "trim":
        new = move_trim(q, rng, TRIM[kind])
        if new is not None and vision.poly_len(new) < (MIN_ADD if kind == "hatch" else 2) * pen:
            new = None
    elif name == "extend":
        new = move_extend(q, rng, step, field)
    else:
        new = None
    return False if new is None else new


def _clip(q, W, H):
    return np.column_stack([np.clip(q[:, 0], 0, W - 1), np.clip(q[:, 1], 0, H - 1)])


# --------------------------------------------------------------------------- Suche

def refine(strokes, kinds, target, scale, plotter=None, max_ms=None, iters=1500, seconds=20.0, seed=0,
           flow_field=None, plan_fn=None):
    """Verbessert die Striche und gibt (beste Striche, Arten, Bericht) zurück.

    kinds: je Strich "hatch" (Schraffur), "line" (Kontur), "detail" (kurzer Detailstrich) oder "fixed" (bleibt,
           z. B. Augen und Mund).
    target: aus build_target (wird hier mit calibrate auf den Entwurf abgestimmt).
    scale: Plotter-Schritte je Pixel. max_ms: Plotzeit-Limit (None = nicht länger als der Entwurf).
    iters / seconds: Abbruch nach so vielen Versuchen bzw. Sekunden (was zuerst eintritt).
    plan_fn: genaue Plotzeit in ms für eine Liste von Strichen (Standard: wie in der App)."""
    t_start = time.perf_counter()
    rng = np.random.default_rng(seed)
    s = plotplan.settings(plotter)
    target = calibrate(target, strokes)
    cv = Canvas(target, strokes, kinds)
    W, H, pen = cv.W, cv.H, cv.pen
    plan_fn = plan_fn or (lambda st: plotplan.plan(st, W, H, plotter)["ms"])
    if flow_field is None:
        flow_field = oneline.orientation_field(target["gray"], 3.0 * max(H, W) / 512)
    step = 1.0 * max(H, W) / 512
    ms_of = [plotplan.stroke_ms(q, scale, s) for q in cv.strokes]
    exact0 = plan_fn(cv.strokes)
    offset = exact0 - sum(ms_of)                    # Leerfahrten usw.: wird regelmäßig neu abgeglichen
    budget = float(max_ms) if max_ms else exact0
    L0 = cv.loss()
    start_parts = cv.parts()

    def time_pen(ms):
        return TIME_W * L0 * max(0.0, ms - budget) / budget

    est = sum(ms_of) + offset
    cur = cv.loss() + time_pen(est)
    best = (est > budget + 1e-6, cur, list(cv.strokes), list(cv.kinds))
    history = [(0, round(cur / cv.norm, 6))]
    stats = {m: [0, 0] for m in ("shift", "bump", "smooth", "trim", "extend", "remove", "add")}
    probe, T0, bad, deficit = [], None, None, None
    it = 0
    while it < iters:
        progress = max(it / iters, (time.perf_counter() - t_start) / max(seconds, 1e-6))
        if progress >= 1:
            break
        if it % 150 == 0:
            bad = cv.badness()
            dmap = cv.w * target["hatch_ok"] * np.maximum(cv.BT[DARK_K] - cv.B[DARK_K] - 0.03, 0)
            dsum = float(dmap.sum())
            deficit = dmap.ravel() / dsum if dsum > 0 else None
            if it:
                offset = plan_fn(cv.strokes) - sum(ms_of)
                est = sum(ms_of) + offset
        it += 1
        mutable = np.array([k != "fixed" for k in cv.kinds], bool)
        if rng.random() < P_ADD or not mutable.any():
            # Schraffur dort ergänzen, wo die Zeichnung heller ist als die Vorlage
            if deficit is None:
                continue
            j = int(rng.choice(len(deficit), p=deficit))
            y, x = divmod(j, W)
            new = trace_hatch(cv, flow_field, x + 0.5, y + 0.5, rng.uniform(6, 16) * pen, step)
            if new is None or vision.poly_len(new) < MIN_ADD * pen:
                continue
            name, i, kind = "add", None, "hatch"
            new = new[::max(1, int(2 * step))] if len(new) > 4 else new
        else:
            # Strich wählen: meist dort, wo der Fehler groß ist
            p = (bad if rng.random() < 0.6 else np.ones(len(bad))) * mutable
            i = int(rng.choice(len(p), p=p / p.sum()))
            kind = cv.kinds[i]
            names, probs = zip(*MOVES[kind])
            name = names[int(rng.choice(len(names), p=np.array(probs) / sum(probs)))]
            new = make_move(cv.strokes[i], kind, name, rng, pen, step, flow_field)
            if new is False:
                continue
        if new is not None:
            new = _clip(new, W, H)
        res = cv.propose(i, new, kind)
        if res is None:
            continue
        delta, ch = res
        new_ms = plotplan.stroke_ms(new, scale, s) if new is not None else 0.0
        new_est = est - (ms_of[i] if i is not None else 0.0) + new_ms
        d_total = delta + time_pen(new_est) - time_pen(est)
        stats[name][0] += 1
        if T0 is None:                       # Temperatur aus den ersten Versuchen ableiten
            probe.append(abs(d_total))
            if len(probe) >= 40:
                T0 = T_START * float(np.median(probe)) + 1e-12
        temp = (T0 or 0.0) * (1e-3 ** progress)
        if not (d_total < 0 or (temp > 0 and rng.random() < math.exp(-d_total / temp))):
            continue
        stats[name][1] += 1
        cv.apply(ch)
        if i is None:
            ms_of.append(new_ms)
            bad = np.append(bad, bad.mean() if len(bad) else 1.0)
        elif new is None:
            ms_of.pop(i)
            bad = np.delete(bad, i)
        else:
            ms_of[i] = new_ms
        est = new_est
        cur = cv.loss() + time_pen(est)
        key = (est > budget + 1e-6, cur)
        if key < best[:2]:
            best = key + (list(cv.strokes), list(cv.kinds))
            history.append((it, round(cur / cv.norm, 6)))

    # Beste Variante neu aufbauen (frei von Rundungsdrift) und die Plotzeit genau nachrechnen.
    # Passt sie nicht (die Näherung lag daneben), Schraffur bzw. Details mit dem geringsten Nutzen je ms weglassen.
    cv = Canvas(target, best[2], best[3], struct_ref=cv.LR)
    exact = plan_fn(cv.strokes)
    dropped = 0
    while exact > budget + 1e-6:
        cands = [j for j, k in enumerate(cv.kinds) if k == "hatch"] or [j for j, k in enumerate(cv.kinds) if k == "detail"]
        if not cands:
            break
        costs = []
        for j in cands:
            d, ch = cv.propose(j, None)
            costs.append((d / max(plotplan.stroke_ms(cv.strokes[j], scale, s), 1.0), j, ch))
        ch = min(costs, key=lambda c: c[0])[2]
        cv.apply(ch)
        dropped += 1
        exact = plan_fn(cv.strokes)
    report = {
        "iterations": it, "seconds": round(time.perf_counter() - t_start, 2),
        "moves": {k: {"tried": v[0], "accepted": v[1]} for k, v in stats.items()},
        "before": {k: round(v, 6) for k, v in start_parts.items()},
        "after": {k: round(v, 6) for k, v in cv.parts().items()},
        "plot_ms_before": round(exact0), "plot_ms_after": round(exact), "budget_ms": round(budget),
        "strokes_before": len(strokes), "strokes_after": len(cv.strokes), "budget_drops": dropped,
        "tone_scale": round(float(target["tone_scale"]), 4), "best_history": history,
    }
    return cv.strokes, cv.kinds, report
