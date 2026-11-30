"""Bildverarbeitung: Papier finden, entzerren, Linienkarten erzeugen und in Polylinien umwandeln,
sowie der Soll/Ist-Vergleich für die Überwachung während des Plottens."""
import base64
import math

import cv2
import numpy as np
from skimage.morphology import skeletonize


# --------------------------------------------------------------------------- Ein-/Ausgabe

def decode_image(data_url: str) -> np.ndarray:
    """dataURL oder reines Base64 -> BGR-Bild"""
    if "," in data_url[:100]:
        data_url = data_url.split(",", 1)[1]
    buf = np.frombuffer(base64.b64decode(data_url), np.uint8)
    img = cv2.imdecode(buf, cv2.IMREAD_COLOR)
    if img is None:
        raise ValueError("Bild konnte nicht gelesen werden")
    return img


def encode_image(img: np.ndarray, fmt: str = "jpg", quality: int = 85, max_dim: int = 900) -> str:
    img = limit_size(img, max_dim)
    if fmt == "png":
        ok, buf = cv2.imencode(".png", img)
        mime = "image/png"
    else:
        ok, buf = cv2.imencode(".jpg", img, [cv2.IMWRITE_JPEG_QUALITY, quality])
        mime = "image/jpeg"
    return f"data:{mime};base64," + base64.b64encode(buf.tobytes()).decode("ascii")


def limit_size(img: np.ndarray, max_dim: int) -> np.ndarray:
    h, w = img.shape[:2]
    s = max_dim / max(h, w)
    if s >= 1:
        return img
    return cv2.resize(img, (max(1, round(w * s)), max(1, round(h * s))), interpolation=cv2.INTER_AREA)


def to_gray(img: np.ndarray) -> np.ndarray:
    return cv2.cvtColor(img, cv2.COLOR_BGR2GRAY) if img.ndim == 3 else img


# --------------------------------------------------------------------------- Geometrie

def order_quad(pts) -> np.ndarray:
    """Sortiert 4 Punkte: oben links, oben rechts, unten rechts, unten links."""
    p = np.asarray(pts, np.float32).reshape(4, 2)
    c = p.mean(0)
    ang = np.arctan2(p[:, 1] - c[1], p[:, 0] - c[0])
    p = p[np.argsort(ang)]                      # im Uhrzeigersinn (Bild-y zeigt nach unten)
    k = int(np.argmin(p.sum(1)))                # Punkt mit kleinstem x+y = oben links
    return np.roll(p, -k, axis=0)


def detect_paper(img: np.ndarray):
    """Sucht das größte helle Viereck (Papier, Postkarte). Liefert (quad_px, score) oder (None, 0)."""
    h0, w0 = img.shape[:2]
    small = limit_size(img, 1000)
    s = small.shape[1] / w0
    gray = cv2.GaussianBlur(to_gray(small), (5, 5), 0)
    area_img = gray.shape[0] * gray.shape[1]
    candidates = []

    # 1) Helligkeit (Papier ist meist heller als der Tisch)
    _, th = cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
    th = cv2.morphologyEx(th, cv2.MORPH_CLOSE, np.ones((9, 9), np.uint8))
    # 2) Kanten
    ed = cv2.dilate(cv2.Canny(gray, 40, 120), np.ones((5, 5), np.uint8))
    for mask in (th, ed):
        cnts, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        for c in sorted(cnts, key=cv2.contourArea, reverse=True)[:5]:
            a = cv2.contourArea(c)
            if a < 0.04 * area_img or a > 0.985 * area_img:
                continue
            peri = cv2.arcLength(c, True)
            quad = None
            for eps in (0.015, 0.025, 0.04, 0.06):
                ap = cv2.approxPolyDP(c, eps * peri, True)
                if len(ap) == 4 and cv2.isContourConvex(ap):
                    quad = ap.reshape(4, 2).astype(np.float32)
                    break
            rect_fit = 0.85
            if quad is None:
                quad = cv2.boxPoints(cv2.minAreaRect(c)).astype(np.float32)
                rect_fit = 0.6
            qa = cv2.contourArea(quad)
            fill = a / max(qa, 1)
            score = (a / area_img) * min(fill, 1 / max(fill, 1e-6)) * rect_fit
            candidates.append((score, quad))
    if not candidates:
        return None, 0.0
    score, quad = max(candidates, key=lambda t: t[0])
    return order_quad(quad / s), float(score)


def quad_size(q: np.ndarray):
    w = max(np.linalg.norm(q[1] - q[0]), np.linalg.norm(q[2] - q[3]))
    h = max(np.linalg.norm(q[3] - q[0]), np.linalg.norm(q[2] - q[1]))
    return w, h


def rectify(img: np.ndarray, quad: np.ndarray, max_dim: int = 1600, aspect: float = None) -> np.ndarray:
    """Entzerrt das Viereck quad (oben links, oben rechts, unten rechts, unten links) zu einem Rechteck."""
    w, h = quad_size(quad)
    if aspect:
        h = w / aspect
    s = max_dim / max(w, h)
    W, H = max(8, round(w * s)), max(8, round(h * s))
    dst = np.array([[0, 0], [W, 0], [W, H], [0, H]], np.float32)
    M = cv2.getPerspectiveTransform(quad.astype(np.float32), dst)
    return cv2.warpPerspective(img, M, (W, H), flags=cv2.INTER_AREA, borderMode=cv2.BORDER_REPLICATE)


# --------------------------------------------------------------------------- Linienkarten (1 = Tinte)

def ink_map(gray: np.ndarray) -> np.ndarray:
    """Dunkle, dünne Striche auf hellem, evtl. ungleichmäßig beleuchtetem Papier -> 0..1"""
    g = gray.astype(np.float32) / 255.0
    h, w = g.shape
    k = max(15, (min(h, w) // 30) | 1)
    bg = cv2.morphologyEx(g, cv2.MORPH_CLOSE, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (k, k)))
    bg = cv2.GaussianBlur(bg, (0, 0), k / 4)
    ink = np.clip((bg - g) / np.maximum(bg, 0.05), 0, 1)
    ref = float(np.percentile(ink, 99.7))
    return np.clip(ink / max(ref, 0.15), 0, 1)


def edge_map(gray: np.ndarray, detail: float, smooth: float) -> np.ndarray:
    g = cv2.GaussianBlur(gray, (0, 0), max(0.3, smooth))
    v = float(np.median(g))
    lo = (0.66 - 0.5 * detail) * v
    hi = (1.33 - 0.6 * detail) * v + 20
    e = cv2.Canny(g, max(5, lo), max(lo + 10, hi), L2gradient=True)
    return e.astype(np.float32) / 255.0


def isolate_object(img: np.ndarray, rect_margin: float = 0.06) -> np.ndarray:
    """Stellt das Objekt in der Bildmitte mit GrabCut frei. Liefert Maske (uint8 0/255)."""
    small = limit_size(img, 640)
    h, w = small.shape[:2]
    mx, my = int(w * rect_margin), int(h * rect_margin)
    mask = np.zeros((h, w), np.uint8)
    bgd, fgd = np.zeros((1, 65), np.float64), np.zeros((1, 65), np.float64)
    cv2.grabCut(small, mask, (mx, my, w - 2 * mx, h - 2 * my), bgd, fgd, 5, cv2.GC_INIT_WITH_RECT)
    fg = np.where((mask == cv2.GC_FGD) | (mask == cv2.GC_PR_FGD), 255, 0).astype(np.uint8)
    n, lab, stats, _ = cv2.connectedComponentsWithStats(fg)
    if n > 1:   # größte Komponente behalten
        big = 1 + int(np.argmax(stats[1:, cv2.CC_STAT_AREA]))
        fg = np.where(lab == big, 255, 0).astype(np.uint8)
    fg = cv2.morphologyEx(fg, cv2.MORPH_CLOSE, np.ones((7, 7), np.uint8))
    return cv2.resize(fg, (img.shape[1], img.shape[0]), interpolation=cv2.INTER_LINEAR)


def silhouette_mask(gray: np.ndarray) -> np.ndarray:
    """Objekt vor gleichmäßigem Hintergrund: Otsu, Vordergrund = was sich vom Rand unterscheidet."""
    g = cv2.GaussianBlur(gray, (0, 0), 2)
    _, th = cv2.threshold(g, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
    border = np.concatenate([th[0], th[-1], th[:, 0], th[:, -1]])
    if border.mean() > 127:          # Rand ist hell -> Objekt ist dunkel
        th = 255 - th
    th = cv2.morphologyEx(th, cv2.MORPH_OPEN, np.ones((5, 5), np.uint8))
    th = cv2.morphologyEx(th, cv2.MORPH_CLOSE, np.ones((9, 9), np.uint8))
    return th


# --------------------------------------------------------------------------- Vektorisierung

_OFFS = ((-1, -1), (-1, 0), (-1, 1), (0, -1), (0, 1), (1, -1), (1, 0), (1, 1))


def trace_skeleton(sk: np.ndarray, spur_len: float = 0):
    """Zerlegt ein 1 px breites Skelett in Polylinien (Liste von [(x, y), ...]).
    spur_len > 0: kurze Seitenäste (freies Ende an einer Verzweigung) werden entfernt."""
    skp = np.pad(sk.astype(bool), 1)
    k = np.ones((3, 3), np.float32)
    k[1, 1] = 0
    deg = cv2.filter2D(skp.astype(np.uint8), -1, k, borderType=cv2.BORDER_CONSTANT)
    is_node = skp & (deg != 2)
    visited = np.zeros_like(skp)
    polys = []
    done_pairs = set()

    def walk(py, px, cy, cx):
        path = [(px, py), (cx, cy)]
        if not is_node[cy, cx]:
            visited[cy, cx] = True
        while not is_node[cy, cx]:
            nxt = None
            for dy, dx in _OFFS:
                ny, nx = cy + dy, cx + dx
                if skp[ny, nx] and (ny != py or nx != px) and (is_node[ny, nx] or not visited[ny, nx]):
                    nxt = (ny, nx)
                    break
            if nxt is None:
                break
            py, px, cy, cx = cy, cx, nxt[0], nxt[1]
            path.append((cx, cy))
            if not is_node[cy, cx]:
                visited[cy, cx] = True
            elif (cy, cx) == (path[0][1], path[0][0]):
                break
        return path

    ys, xs = np.nonzero(is_node)
    for y, x in zip(ys.tolist(), xs.tolist()):
        for dy, dx in _OFFS:
            ny, nx = y + dy, x + dx
            if not skp[ny, nx]:
                continue
            if is_node[ny, nx]:
                key = (min((y, x), (ny, nx)), max((y, x), (ny, nx)))
                if key not in done_pairs:
                    done_pairs.add(key)
                    polys.append([(x, y), (nx, ny)])
            elif not visited[ny, nx]:
                polys.append(walk(y, x, ny, nx))
    # Geschlossene Schleifen ohne Knoten
    rest = skp & ~visited & ~is_node
    ys, xs = np.nonzero(rest)
    for y, x in zip(ys.tolist(), xs.tolist()):
        if visited[y, x]:
            continue
        visited[y, x] = True
        for dy, dx in _OFFS:
            ny, nx = y + dy, x + dx
            if skp[ny, nx] and not visited[ny, nx]:
                p = walk(y, x, ny, nx)
                p.append(p[0])
                polys.append(p)
                break
    if spur_len > 0:
        def kind(pt):
            d = deg[pt[1], pt[0]]
            return "end" if d <= 1 else "junction" if d >= 3 else "path"
        kept = []
        for p in polys:
            a, b = kind(p[0]), kind(p[-1])
            if {a, b} == {"end", "junction"} and poly_len(p) < spur_len:
                continue
            kept.append(p)
        polys = kept
    return [[(x - 1, y - 1) for x, y in p] for p in polys]


def merge_polylines(polys, tol=1.5):
    """Verbindet Polylinien, deren Enden aneinanderstoßen (weniger Stift-Absetzen)."""
    polys = [list(p) for p in polys if len(p) >= 2]
    cell = max(tol, 1.0)
    grid = {}

    def key(pt):
        return (int(pt[0] // cell), int(pt[1] // cell))

    for i, p in enumerate(polys):
        for end in (0, 1):
            grid.setdefault(key(p[-1 if end else 0]), []).append((i, end))
    used = [False] * len(polys)

    def find(pt, self_i):
        kx, ky = key(pt)
        best, bd = None, tol * tol
        for gx in (kx - 1, kx, kx + 1):
            for gy in (ky - 1, ky, ky + 1):
                for j, end in grid.get((gx, gy), ()):
                    if used[j] or j == self_i:
                        continue
                    q = polys[j][-1 if end else 0]
                    d = (q[0] - pt[0]) ** 2 + (q[1] - pt[1]) ** 2
                    if d <= bd:
                        best, bd = (j, end), d
        return best

    out = []
    for i in range(len(polys)):
        if used[i]:
            continue
        used[i] = True
        cur = polys[i]
        for direction in (1, 0):        # erst am Ende, dann am Anfang anhängen
            while True:
                pt = cur[-1] if direction else cur[0]
                m = find(pt, i)
                if m is None:
                    break
                j, end = m
                used[j] = True
                q = polys[j]
                if direction:
                    cur = cur + (q[::-1] if end else q)[1:]
                else:
                    cur = (q if end else q[::-1])[:-1] + cur
        out.append(cur)
    return out


def poly_len(p):
    a = np.asarray(p, np.float32)
    return float(np.sum(np.linalg.norm(np.diff(a, axis=0), axis=1))) if len(a) > 1 else 0.0


def simplify(p, eps):
    if len(p) < 3 or eps <= 0:
        return p
    a = np.asarray(p, np.float32).reshape(-1, 1, 2)
    closed = len(p) > 3 and p[0] == p[-1]
    r = cv2.approxPolyDP(a, eps, False).reshape(-1, 2)
    if closed and (r[0] != r[-1]).any():
        r = np.vstack([r, r[:1]])
    return r.tolist()


def vectorize_map(ink: np.ndarray, threshold: float, min_len: float, min_area: int = None,
                  eps: float = 0.7, already_thin: bool = False, hole_area: float = None, spur_len: float = None,
                  close: bool = True):
    """Linienkarte (0..1) -> Polylinien über Schwellwert (mit Hysterese), Skelett und Verfolgung."""
    b = (ink >= threshold).astype(np.uint8)
    if not already_thin and close:
        b = cv2.morphologyEx(b, cv2.MORPH_CLOSE, np.ones((3, 3), np.uint8))
    if min_area is None:
        min_area = max(4, int(min_len))
    if hole_area is None:
        hole_area = (min_len * 0.6) ** 2
    if spur_len is None:
        spur_len = min_len * 0.6
    n, lab, stats, _ = cv2.connectedComponentsWithStats(b, connectivity=8)
    keep = np.zeros(n, bool)
    keep[1:] = stats[1:, cv2.CC_STAT_AREA] >= min_area
    if not already_thin:
        # Hysterese: schwache Linien nur behalten, wenn sie an einer kräftigen Linie hängen (wie bei Canny)
        strong = ink >= min(0.92, threshold + 0.25)
        has_strong = np.bincount(lab[strong].ravel(), minlength=n) > 0
        keep &= has_strong
    b = keep[lab]
    if already_thin:
        sk = b
    else:
        b = fill_small_holes(b.astype(np.uint8), hole_area)
        sk = skeletonize(b > 0)
    polys = trace_skeleton(sk, spur_len=0 if already_thin else spur_len)
    polys = merge_polylines(polys, tol=1.5)
    polys = [simplify(p, eps) for p in polys if poly_len(p) >= min_len]
    return polys


def fill_small_holes(b: np.ndarray, max_area: float) -> np.ndarray:
    """Füllt Löcher bis max_area Pixel (sonst entstehen beim Skelett Maschen statt Linien)."""
    if max_area <= 0:
        return b
    inv = (1 - b).astype(np.uint8)
    n, lab, stats, _ = cv2.connectedComponentsWithStats(inv, connectivity=4)
    small = np.zeros(n, bool)
    small[1:] = stats[1:, cv2.CC_STAT_AREA] <= max_area
    # Hintergrund, der den Bildrand berührt, ist kein Loch
    edge = np.unique(np.concatenate([lab[0], lab[-1], lab[:, 0], lab[:, -1]]))
    small[edge] = False
    out = b.copy()
    out[small[lab]] = 1
    return out


def contour_polys(mask: np.ndarray, min_len: float, eps: float = 1.0, largest: bool = False):
    """Konturen einer Maske; largest=True: nur der äußere Umriss des größten Objekts."""
    cnts, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL if largest else cv2.RETR_LIST, cv2.CHAIN_APPROX_NONE)
    if largest and cnts:
        cnts = [max(cnts, key=cv2.contourArea)]
    out = []
    for c in cnts:
        if cv2.arcLength(c, True) < min_len:
            continue
        a = cv2.approxPolyDP(c, eps, True).reshape(-1, 2).tolist()
        if len(a) >= 2:
            out.append(a + [a[0]])
    return out


def normalize_ink(ink: np.ndarray) -> np.ndarray:
    """Skaliert eine Linienkarte so, dass ihre kräftigen Linien ~1 erreichen.
    Dunkle/kontrastarme Kamerabilder liefern sonst so schwache Karten, dass kaum etwas die Schwelle schafft."""
    lines = ink[ink > 0.08]
    if lines.size < 50:
        return ink
    ref = float(np.percentile(lines, 95))
    return np.clip(ink / max(ref, 0.2), 0, 1)


def ink_preview(ink: np.ndarray, polys=None) -> np.ndarray:
    """Vorschau wie geplottet: die gefundenen Linien kräftig, die KI-Linienkarte nur blass dahinter."""
    v = (255 - np.clip(ink, 0, 1) * 45).astype(np.uint8)
    img = cv2.cvtColor(v, cv2.COLOR_GRAY2BGR)
    if polys:
        th = max(2, round(max(ink.shape) / 400))
        for p in polys:
            a = np.round(np.asarray(p)).astype(np.int32).reshape(-1, 1, 2)
            cv2.polylines(img, [a], False, (51, 36, 29), th, cv2.LINE_AA)
    return img


# --------------------------------------------------------------------------- Soll/Ist-Vergleich

def _resample(poly, step):
    """Punkte im Abstand step entlang der Polylinie."""
    a = np.asarray(poly, np.float64)
    if len(a) < 2:
        return a
    seg = np.linalg.norm(np.diff(a, axis=0), axis=1)
    cum = np.concatenate([[0], np.cumsum(seg)])
    total = cum[-1]
    if total < 1e-9:
        return a[:1]
    n = max(2, int(math.ceil(total / step)) + 1)
    t = np.linspace(0, total, n)
    x = np.interp(t, cum, a[:, 0])
    y = np.interp(t, cum, a[:, 1])
    return np.stack([x, y], 1)


def check_drawing(frame: np.ndarray, corners_norm, work_w: float, work_h: float, spm: float,
                  polys, recent_from: int = None, tol_mm: float = 0.8, min_gap_mm: float = 1.5,
                  pen_mm: float = 0.5, sensitivity: float = 0.5, search_mm: float = 3.0, report_from: int = 0,
                  alt_offsets_mm=None):
    """Vergleicht die erwarteten Linien (Plotter-Schritte, x in [-W/2, W/2], y in [0, H])
    mit dem Kamerabild. corners_norm: Ecken des Arbeitsbereichs im Kamerabild (0..1),
    Reihenfolge Start-Seite links, Start-Seite rechts, gegenüber rechts, gegenüber links."""
    fh, fw = frame.shape[:2]
    cam = np.asarray(corners_norm, np.float32).reshape(4, 2) * np.array([fw, fh], np.float32)
    s = min(1.0, 1400.0 / work_w)                 # Pixel pro Schritt im entzerrten Bild
    RW, RH = int(round(work_w * s)), int(round(work_h * s))
    dst = np.array([[0, 0], [RW, 0], [RW, RH], [0, RH]], np.float32)
    M = cv2.getPerspectiveTransform(cam, dst)
    rect = cv2.warpPerspective(frame, M, (RW, RH), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
    valid = cv2.warpPerspective(np.full((fh, fw), 255, np.uint8), M, (RW, RH), flags=cv2.INTER_NEAREST) > 0
    gray = to_gray(rect)

    px_mm = spm * s                              # Pixel pro mm im entzerrten Bild
    pen_px = max(1.0, pen_mm * px_mm)
    ink = ink_map(gray)
    thr = 0.55 - 0.4 * float(np.clip(sensitivity, 0, 1))
    ink_b = (ink >= thr).astype(np.uint8)
    n, lab, stats, _ = cv2.connectedComponentsWithStats(ink_b, connectivity=8)
    keep = np.zeros(n, bool)
    keep[1:] = stats[1:, cv2.CC_STAT_AREA] >= max(3, int(pen_px * pen_px))
    ink_b = keep[lab].astype(np.uint8)

    # Verdeckung (Plotter-Rahmen, Hand, Schatten): große, flächig dunkle Bereiche
    kk = max(5, int(pen_px * 5) | 1)
    solid = cv2.morphologyEx(ink_b, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (kk, kk)))
    very_dark = (gray < 50).astype(np.uint8)
    very_dark = cv2.morphologyEx(very_dark, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (kk, kk)))
    occl = cv2.dilate(np.maximum(solid, very_dark), np.ones((kk, kk), np.uint8)) > 0
    unknown_mask = occl | ~valid

    dist = cv2.distanceTransform((1 - ink_b).astype(np.uint8), cv2.DIST_L2, 3)
    # Für den Lageabgleich: Abstand zur Strich-MITTE (genauer als zur Strichfläche)
    center = skeletonize(ink_b > 0)
    dist_c = cv2.distanceTransform((~center).astype(np.uint8), cv2.DIST_L2, 3)

    # Erwartete Linien abtasten (alle 0,5 mm)
    step_steps = 0.5 * spm
    samples, owner = [], []
    for i, p in enumerate(polys):
        if len(p) < 1:
            continue
        r = _resample(p, step_steps)
        samples.append(r)
        owner.append(np.full(len(r), i, np.int32))
    if not samples:
        raise ValueError("Es wurden noch keine Linien gezeichnet, die geprüft werden könnten")
    world = np.concatenate(samples)
    own = np.concatenate(owner)
    u = (world[:, 0] + work_w / 2) * s
    v = world[:, 1] * s

    def lookup(arr, uu, vv):
        xi = np.clip(np.round(uu).astype(np.int32), 0, RW - 1)
        yi = np.clip(np.round(vv).astype(np.int32), 0, RH - 1)
        return arr[yi, xi]

    inside = (u >= 0) & (u < RW) & (v >= 0) & (v < RH)
    known0 = inside & ~lookup(unknown_mask, u, v)

    cap = 3 * tol_mm * px_mm
    rad = int(math.ceil(search_mm * px_mm))

    def register(sel):
        idx = np.nonzero(sel)[0]
        if len(idx) < 30:
            return np.zeros(2), None
        if len(idx) > 5000:
            idx = idx[np.linspace(0, len(idx) - 1, 5000).astype(int)]
        uu, vv = u[idx], v[idx]
        dm = np.minimum(dist_c, cap)

        def cost(dx, dy):
            return float(lookup(dm, uu + dx, vv + dy).mean())
        best = (cost(0, 0), 0, 0)
        stp = max(1, rad // 12)
        for dy in range(-rad, rad + 1, stp):
            for dx in range(-rad, rad + 1, stp):
                c = cost(dx, dy)
                if c < best[0]:
                    best = (c, dx, dy)
        _, bx, by = best
        for dy in range(by - stp, by + stp + 1):
            for dx in range(bx - stp, bx + stp + 1):
                c = cost(dx, dy)
                if c < best[0]:
                    best = (c, dx, dy)
        return np.array([best[1], best[2]], np.float64), best[0]

    # Ältere Linien -> Lagefehler der Kamera-Kalibrierung; neueste Linien -> zusätzlich Schrittverlust
    recent = (own >= recent_from) if recent_from else np.zeros(len(own), bool)
    old_sel, rec_sel = known0 & ~recent, known0 & recent
    if recent_from and old_sel.sum() >= 30 and rec_sel.sum() >= 30:
        off_px, off_cost = register(old_sel)
        rec_px, rec_cost = register(rec_sel)
        drift_px = rec_px - off_px
    else:
        off_px, off_cost = register(known0)
        rec_cost = None
        drift_px = np.zeros(2)

    # Jede Linie wird dem passenden Versatz zugeordnet: keiner, der eben gemessene Schrittverlust oder ein früher
    # bereits erkannter. So gelten verschoben gezeichnete Linien nicht als „fehlend“ (sonst würden sie doppelt gezeichnet).
    tol_px = tol_mm * px_mm + pen_px / 2
    cands = [np.zeros(2)]
    if np.hypot(*drift_px) >= 0.4 * px_mm:
        cands.append(drift_px)
    for a in (alt_offsets_mm or []):
        cands.append(np.asarray(a, np.float64) * px_mm)
    n_poly = int(own.max()) + 1
    best_frac = np.full(n_poly, -1.0)
    choice = np.zeros(n_poly, np.int32)
    evals = []
    for ci, c in enumerate(cands):
        uu, vv = u + off_px[0] + c[0], v + off_px[1] + c[1]
        ins = (uu >= 0) & (uu < RW) & (vv >= 0) & (vv < RH)
        kn = ins & ~lookup(unknown_mask, uu, vv)
        okc = lookup(dist, uu, vv) <= tol_px
        evals.append((uu, vv, kn, okc))
        cnt = np.bincount(own, weights=kn, minlength=n_poly)
        good = np.bincount(own, weights=kn & okc, minlength=n_poly)
        frac = np.where(cnt > 0, good / np.maximum(cnt, 1), 0.0)
        # Ein anderer Versatz muss deutlich besser passen als „kein Versatz“
        if ci == 0:
            better = np.ones(n_poly, bool)
        else:
            # mindestens halb so viele Fehlstellen und spürbar mehr Treffer
            better = ((1 - frac) < 0.5 * (1 - best_frac)) & (frac >= best_frac + 0.1) & (cnt >= 6)
        choice[better] = ci
        best_frac[better] = frac[better]
    pick = choice[own]
    us = np.choose(pick, [e[0] for e in evals])
    vs = np.choose(pick, [e[1] for e in evals])
    known = np.choose(pick, [e[2] for e in evals]).astype(bool)
    ok = np.choose(pick, [e[3] for e in evals]).astype(bool)
    miss = known & ~ok
    # Anteil der neuesten (sichtbaren) Linienpunkte, die eindeutig zum gemessenen Schrittverlust passen
    drift_support = 0.0
    if len(cands) > 1 and cands[1] is drift_px and rec_sel.sum():
        drift_support = float(((pick == 1) & rec_sel).sum() / rec_sel.sum())

    # Fehlende Stücke zu Polylinien zusammenfassen (in Schritten, ohne Kamera-Lagefehler, aber mit dem Versatz
    # der jeweiligen Linie, damit die Korrektur auf der tatsächlich gezeichneten Linie landet)
    world_fix = world + np.stack(cands)[pick] / s
    missing = []
    min_pts = max(2, int(math.ceil(min_gap_mm / 0.5)))
    start = 0
    N = len(world)
    while start < N:
        i = start
        while i < N and own[i] == own[start]:
            i += 1
        m = miss[start:i] if own[start] >= report_from else np.zeros(i - start, bool)
        k = 0
        while k < len(m):
            if m[k]:
                j = k
                while j < len(m) and m[j]:
                    j += 1
                if j - k >= min_pts:
                    a, b = max(0, k - 1), min(len(m), j + 1)
                    missing.append(np.round(world_fix[start + a:start + b], 1).tolist())
                k = j
            else:
                k += 1
        start = i

    n_known = int(known.sum())
    n_ok = int((known & ok).sum())
    coverage = n_ok / n_known if n_known else 0.0

    # Vorschau: entzerrtes Foto, grün = gezeichnet, rot = fehlt, grau = nicht sichtbar
    pv = rect.copy()
    pv[unknown_mask] = (pv[unknown_mask] * 0.45 + 60).astype(np.uint8)
    rr = max(1, int(round(pen_px * 0.6)))
    for (x, y, k_, o_, m_) in zip(us, vs, known, ok, miss):
        if not (0 <= x < RW and 0 <= y < RH):
            continue
        col = (0, 0, 230) if m_ else (40, 170, 40) if (k_ and o_) else (150, 150, 150)
        cv2.circle(pv, (int(x), int(y)), rr, col, -1, cv2.LINE_AA)

    to_mm = 1.0 / px_mm
    return {
        "coverage": coverage,
        "known_frac": n_known / max(1, N),
        "checked_mm": n_known * 0.5,
        "missing_mm": int(miss.sum()) * 0.5,
        "missing": missing,
        "offset_mm": (off_px * to_mm).round(2).tolist(),
        "drift_mm": (drift_px * to_mm).round(2).tolist(),
        "align_cost_mm": None if off_cost is None else round(off_cost * to_mm, 3),
        "drift_cost_mm": None if rec_cost is None else round(rec_cost * to_mm, 3),
        "drift_support": round(drift_support, 3),
        "preview": encode_image(pv, "jpg", 82, 1000),
    }
