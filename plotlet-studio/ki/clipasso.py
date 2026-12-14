"""CLIPasso-Skizze als Porträt-Stil (braucht eine NVIDIA-Grafikkarte).

Nachbau des Verfahrens aus Vinker et al., „CLIPasso: Semantically-Aware Object Sketching“ (SIGGRAPH 2022)
nach dem Paper, ohne den Original-Code (Lizenz CC BY-NC-SA) und ohne diffvg.

Grundverfahren (paper=True):
  * Striche: kubische Bézier-Kurven (4 Kontrollpunkte), schwarz auf weiß, in echter Stiftbreite
  * Start: Punkte aus einer Salienzkarte. Abweichung vom Paper: statt der Relevanzkarte des ViT-B/32
    (Chefer et al.) der Gradient des CLIP-Bildmerkmals nach dem Bild, geglättet, mal einer XDoG-Kantenkarte
  * Hintergrund weiß (Personen-Segmentierung aus oneline statt U2-Net)
  * Verlust: L2 auf den Zwischenschichten 2 und 3 von CLIP RN101 (Form) + 0,1 × (1 − Kosinus) der
    CLIP-Bildmerkmale (Inhalt), je über 4 gemeinsame Augmentierungen (Perspektive, Ausschnitt)
  * Adam, Lernrate 1,0, 2000 Schritte, Rasterizer aus clipdraw.py

Verbesserungen für Porträts auf dem Plotter (Standard):
  * Eigener Rasterizer: jeder Strich nur in seinem Ausschnitt, ohne Neuberechnung beim Rückwärtsschritt
  * Früher Stopp, sobald die Zielgröße nicht mehr fällt
  * Zweite Ansicht nur auf das Gesicht (bei 224 px fürs ganze Porträt hat das Gesicht sonst ~70 px)
  * Strafe für Tinte auf Tinte (Striche, die sich überlagern, verlaufen mit echtem Stift)
  * start="draft": Start aus dem Porträt mit Stiftheben statt aus Zufallspunkten. Dessen Striche werden in
    Bézier-Stücke umgewandelt und nur verfeinert; Augen, Mund und Brauen bleiben unverändert.

Versuch (Standard: aus, id_w=0): Identitätsziel mit einem Gesichtserkennungsnetz (ArcFace, siehe Identity).
"""
import threading
import time

import cv2
import numpy as np
import torch
import torch.nn.functional as F
import torchvision.transforms as T
import torchvision.transforms.functional as TF

import clipdraw
import oneline
import vision
from paths import MODELS_DIR

SIZE = 224
MEAN = torch.tensor(clipdraw.OPENAI_MEAN)[:, None, None]
STD = torch.tensor(clipdraw.OPENAI_STD)[:, None, None]
FACE_W = 1.0            # Gewicht der Gesichtsansicht (gleich viel wie das ganze Porträt)
OVERLAP_W = 2.0         # Strafe für überlagerte Tinte (Mittel über das Bild)
PIECE = 12.0            # Länge der Bézier-Stücke beim Start aus dem Entwurf (Pixel bei 224 px)

# Versuch Identitätsziel: Gesichtserkennungsnetz ViT-Ti/8 mit ArcFace-Verlust auf MS1MV3 (22 MB, Hugging Face,
# Lizenz auf der Modellseite nicht angegeben, Trainingsdaten nur für Forschung). Bewertet wird weiter mit SFace.
ARCFACE_REPO = "gaunernst/vit_tiny_patch8_112.arcface_ms1mv3"
ARC_TEMPLATE = np.array([[38.2946, 51.6963], [73.5318, 51.5014], [56.0252, 71.7366], [41.5493, 92.3655],
                         [70.7299, 92.2041]], np.float32)                 # Zielpunkte der 5 Gesichtspunkte (112 px)

_rn101 = {}
_arc = {}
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


def load_arcface(device):
    with _lock:
        if device.type not in _arc:
            import timm
            from huggingface_hub import hf_hub_download
            from safetensors.torch import load_file
            path = hf_hub_download(ARCFACE_REPO, "model.safetensors", cache_dir=str(MODELS_DIR))
            net = timm.create_model("vit_tiny_patch16_224", patch_size=8, img_size=112, num_classes=512, pretrained=False)
            net.load_state_dict(load_file(path))
            _arc[device.type] = net.eval().requires_grad_(False).to(device)
        return _arc[device.type]


def arc_matrix(lm):
    """Ähnlichkeitstransformation: 5 Gesichtspunkte (Augen, Nase, Mundwinkel) -> 112er-ArcFace-Ausschnitt."""
    m, _ = cv2.estimateAffinePartial2D(np.asarray(lm, np.float32).reshape(5, 2), ARC_TEMPLATE, method=cv2.LMEDS)
    return m


def arc_embed(net, x112):
    """x112 [B, 3, 112, 112] RGB in 0..1 -> normierte Merkmale [B, 512]."""
    return F.normalize(net((x112 - 0.5) / 0.5), dim=1)


class Identity:
    """Identitätsziel 1 − Kosinus(ArcFace(Zeichnung), ArcFace(Foto)).

    Beide Bilder werden über die Gesichtspunkte des Fotos gleich ausgerichtet (wie SFace bei der Bewertung). Die
    Zeichnung wird leicht weichgezeichnet und über n_aug kleine Verschiebungen gemittelt, damit das Netz nicht auf
    einzelne Pixel reagiert, sondern auf die Gesichtszüge."""

    def __init__(self, net, lm, photo, device, blur=1.0, n_aug=2, seed=0):
        minv = cv2.invertAffineTransform(arc_matrix(lm))
        ys, xs = np.mgrid[0:112, 0:112].astype(np.float32)
        src = np.stack([xs, ys, np.ones_like(xs)], -1) @ minv.T.astype(np.float32)    # 112er-Pixel -> Bildpixel
        self.grid = torch.from_numpy((2 * src + 1) / SIZE - 1)[None].to(device)
        self.net, self.blur, self.n_aug = net, blur, n_aug
        self.gen = torch.Generator().manual_seed(seed)          # eigener Zufall: CLIP-Augmentierungen bleiben wie ohne Ziel
        with torch.no_grad():
            self.target = arc_embed(net, self.warp(photo))

    def warp(self, x):
        return F.grid_sample(x, self.grid.expand(len(x), -1, -1, -1), mode="bilinear", padding_mode="border",
                             align_corners=False)

    def __call__(self, white):
        a = self.warp(white[None, None].expand(1, 3, SIZE, SIZE))
        if self.blur:
            a = TF.gaussian_blur(a, 5, self.blur)
        views = [a]
        for _ in range(self.n_aug):
            r = torch.rand(4, generator=self.gen).tolist()
            views.append(TF.affine(a, angle=8 * r[0] - 4, translate=[round(6 * r[1] - 3), round(6 * r[2] - 3)],
                                   scale=0.95 + 0.1 * r[3], shear=[0.0], fill=[1.0]))
        e = arc_embed(self.net, torch.cat(views, 0))
        return 1 - (e @ self.target.T).mean()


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


# --------------------------------------------------------------------------- Bézier-Stücke aus Polylinien

def _basis(t):
    t = np.asarray(t, np.float64)[:, None]
    return np.hstack([(1 - t) ** 3, 3 * (1 - t) ** 2 * t, 3 * (1 - t) * t ** 2, t ** 3])


def fit_cubic(p):
    """Kubische Bézier-Kurve durch eine Polylinie (Enden fest, innere Kontrollpunkte nach kleinsten Quadraten)."""
    p = np.asarray(p, np.float64)
    a, b = p[0], p[-1]
    line = np.array([a, a + (b - a) / 3, a + 2 * (b - a) / 3, b])
    if len(p) < 3:
        return line
    cum = np.concatenate([[0], np.cumsum(np.linalg.norm(np.diff(p, axis=0), axis=1))])
    if cum[-1] < 1e-6:
        return line
    t = cum / cum[-1]                                   # Start: Bogenlänge; danach Punkte auf die Kurve projizieren
    dense_t = np.linspace(0, 1, 200)
    for _ in range(4):
        B = _basis(t)
        rhs = p - np.outer(B[:, 0], a) - np.outer(B[:, 3], b)
        inner, *_ = np.linalg.lstsq(B[:, 1:3], rhs, rcond=None)
        curve = np.vstack([a, inner, b])
        dense = _basis(dense_t) @ curve
        t = dense_t[np.linalg.norm(p[:, None] - dense[None], axis=2).argmin(1)]
        t[0], t[-1] = 0.0, 1.0
    return curve


def split_poly(p, max_len):
    """Polylinie in Stücke von höchstens max_len Länge (aufeinanderfolgende Stücke teilen ihren Endpunkt)."""
    p = np.asarray(p, np.float64)
    cum = np.concatenate([[0], np.cumsum(np.linalg.norm(np.diff(p, axis=0), axis=1))])
    n = max(1, int(np.ceil(cum[-1] / max_len)))
    cuts = np.linspace(0, cum[-1], n + 1)
    out = []
    for lo, hi in zip(cuts[:-1], cuts[1:]):
        inner = p[(cum > lo) & (cum < hi)]
        ends = [np.array([np.interp(t, cum, p[:, 0]), np.interp(t, cum, p[:, 1])]) for t in (lo, hi)]
        out.append(np.vstack([ends[0], inner, ends[1]]))
    return out


def segments_as_cubics(p):
    """Jedes Geradenstück einer Polylinie als (gerade) Bézier-Kurve – für Striche, die exakt bleiben sollen."""
    p = np.asarray(p, np.float64)
    a, b = p[:-1], p[1:]
    return np.stack([a, a + (b - a) / 3, a + 2 * (b - a) / 3, b], 1)


def sample_cubics(pts, per=8):
    """[S, 4, 2] -> [S, per, 2] Punkte entlang der Kurven."""
    B = _basis(np.linspace(0, 1, per))
    return np.einsum("kj,sjd->skd", B, np.asarray(pts, np.float64))


def sample_cubic(c, step):
    """Eine Kurve [4, 2] mit etwa `step` Abstand abtasten (gestreckte Stücke bleiben rund)."""
    c = np.asarray(c, np.float64)
    n = int(np.clip(np.ceil(np.linalg.norm(np.diff(c, axis=0), axis=1).sum() / step), 3, 200)) + 1
    return _basis(np.linspace(0, 1, n)) @ c


# --------------------------------------------------------------------------- Schneller Rasterizer

class FastRenderer:
    """Wie clipdraw.Renderer (weiche Striche, 1 = weiß), aber jeder Strich nur in seinem Ausschnitt statt im
    ganzen Bild, ohne Neuberechnung beim Rückwärtsschritt. Liefert dazu die überlagerte Tinte."""

    def __init__(self, size, device, samples=12, soft=0.5, budget=12_000_000):
        self.size, self.soft, self.budget, self.device = size, soft, budget, device
        t = torch.linspace(0, 1, samples, device=device)
        self.B = torch.stack([(1 - t) ** 3, 3 * (1 - t) ** 2 * t, 3 * (1 - t) * t ** 2, t ** 3], 1)
        self._offs = {}

    def offsets(self, P):
        if P not in self._offs:
            ys, xs = torch.meshgrid(torch.arange(P, device=self.device), torch.arange(P, device=self.device), indexing="ij")
            self._offs[P] = torch.stack([xs, ys], -1).reshape(-1, 2).float()
        return self._offs[P]

    def parts(self, pts, half_w):
        """Summen für das Bild: log(1 − Deckung) und Deckung je Pixel (für fest stehende Striche einmal vorab)."""
        n = self.size
        logs = torch.zeros(n * n, device=pts.device)
        cover = torch.zeros(n * n, device=pts.device)
        if not len(pts):
            return logs, cover
        poly = torch.einsum("kj,sjd->skd", self.B, pts)                  # [S, K, 2]
        m = half_w + 6 * self.soft + 1
        lo = (poly.detach().amin(1) - m).floor().clamp(0, n - 1)
        hi = (poly.detach().amax(1) + m).ceil().clamp(1, n)
        # Nach Ausschnittgröße sortieren und so viele Striche je Block nehmen, wie in den Speicherrahmen passen:
        # sonst bekommen alle Striche eines Blocks den Ausschnitt des größten
        size = (hi - lo).amax(1).long().clamp(min=1).cpu().numpy()
        order = np.argsort(size, kind="stable")
        segs = poly.shape[1] - 1
        i = 0
        while i < len(order):
            j = i + 1
            while j < len(order) and (j - i + 1) * segs * int(size[order[j]]) ** 2 <= self.budget:
                j += 1
            sel = torch.as_tensor(order[i:j], device=pts.device)
            P = int(size[order[j - 1]])
            c, l0 = poly[sel], lo[sel]
            i = j
            grid = l0[:, None] + self.offsets(P)[None] + 0.5             # [s, P*P, 2]
            a, b = c[:, :-1], c[:, 1:]
            ab = b - a
            ap = grid[:, None] - a[:, :, None]                           # [s, m, P*P, 2]
            t = ((ap * ab[:, :, None]).sum(-1) / (ab * ab).sum(-1, keepdim=True).clamp_min(1e-6)).clamp(0, 1)
            d2 = ((ap - t[..., None] * ab[:, :, None]) ** 2).sum(-1).min(1).values
            alpha = torch.sigmoid((half_w - torch.sqrt(d2 + 1e-6)) / self.soft) * (grid < n).all(-1)
            idx = (grid[..., 1].long().clamp(max=n - 1) * n + grid[..., 0].long().clamp(max=n - 1)).reshape(-1)
            logs = logs.index_add(0, idx, torch.log1p(-alpha.clamp(max=0.995)).reshape(-1))
            cover = cover.index_add(0, idx, alpha.reshape(-1))
        return logs, cover

    def render(self, pts, half_w, base=None):
        """Bild (1 = weiß) und überlagerte Tinte; base = vorab berechnete parts() fest stehender Striche."""
        n = self.size
        logs, cover = self.parts(pts, half_w)
        if base is not None:
            logs, cover = logs + base[0], cover + base[1]
        white = torch.exp(logs).reshape(n, n)
        overlap = (cover.reshape(n, n) - (1 - white)).clamp_min(0)       # Tinte, die auf Tinte liegt
        return white, overlap


# --------------------------------------------------------------------------- Optimierung

def sketch(v, img, n_strokes, iters, device, seed=0, width=1.5, n_aug=4, progress=None, cancelled=None, every=25,
           init=None, fixed=None, face=None, face_img=None, overlap_w=0.0, patience=None, lr=1.0, fast=False,
           ident=None, id_w=0.0):
    """Optimiert Striche für das Bild img [1, 3, 224, 224] (0..1, weißer Hintergrund).

    init: Startkurven [S, 4, 2] statt Zufallspunkten aus der Salienzkarte (dann wird n_strokes ignoriert), oder
    (Punkte [N, 2], Index [S, 4]): Kurven aus gemeinsamen Punkten, damit aneinanderhängende Stücke eines Strichs
    verbunden bleiben (wie Pfade mit mehreren Segmenten);
    fixed: Kurven [F, 4, 2], die mitgezeichnet, aber nicht verändert werden; face: (x0, y0, Seite) eines
    Gesichtsausschnitts in 224er-Koordinaten mit face_img als Vorlage; overlap_w: Strafe für überlagerte Tinte;
    patience: früher Stopp, wenn die Zielgröße so viele Schritte lang nicht mehr um 0,2 % fällt; fast: eigener
    Rasterizer (sonst der aus clipdraw.py wie im Grundverfahren).
    progress(it, pts, werte) alle `every` Schritte mit dem Mittel seit der letzten Meldung: form (Abweichung in den
    CLIP-Formschichten), sim (CLIP-Ähnlichkeit 0..1) und loss (die optimierte Zielgröße).
    cancelled() bricht ab (Zwischenstand bleibt). ident: optionales Identitätsziel (Identity) auf der
    Gesichtsansicht (ohne face auf dem ganzen Bild), mit id_w gewichtet; bei id_w=0 wird es nur mitgemessen (Wert id).
    Rückgabe: (Kurven, ausgeführte Schritte)."""
    rng = np.random.default_rng(seed)
    torch.manual_seed(seed)
    if isinstance(init, tuple):
        param = torch.tensor(np.asarray(init[0], np.float32), device=device, requires_grad=True)
        index = torch.as_tensor(np.asarray(init[1]), device=device, dtype=torch.long)
    else:
        start = init if init is not None else init_strokes(saliency(v, img), n_strokes, rng)
        param = torch.tensor(np.asarray(start, np.float32).reshape(-1, 2), device=device, requires_grad=True)
        index = torch.arange(len(param), device=device).reshape(-1, 4)
    fix = torch.tensor(np.asarray(fixed, np.float32), device=device) if fixed is not None and len(fixed) else None
    def to_face(p):
        fx, fy, fs = face
        return (p - p.new_tensor([fx, fy])) * (SIZE / fs)
    if fast or overlap_w:
        fr = FastRenderer(SIZE, device)
        # Fest stehende Striche nur einmal rastern (je Ansicht)
        with torch.no_grad():
            base = fr.parts(fix, width / 2) if fix is not None else None
            base_face = fr.parts(to_face(fix), width / 2 * SIZE / face[2]) if fix is not None and face is not None else None

        def render(p, hw, face_view=False):
            return fr.render(p, hw, base_face if face_view else base)
    else:
        cr = clipdraw.Renderer(SIZE, device)

        def render(p, hw, face_view=False):
            return cr.render(torch.cat([p, fix]) if fix is not None else p, hw), None
    opt = torch.optim.Adam([param], lr=lr)
    aug = T.Compose([T.RandomPerspective(fill=1, p=1.0, distortion_scale=0.5),
                     T.RandomResizedCrop(SIZE, scale=(0.8, 0.8), ratio=(1.0, 1.0), antialias=True)])
    n_face = 2 if face is not None else 0
    acc_form = acc_sim = acc_loss = acc_id = 0.0
    n_acc, best, best_it, it = 0, float("inf"), 0, 0
    for it in range(1, iters + 1):
        if cancelled and cancelled():
            it -= 1
            break
        pts = param[index]                                               # [S, 4, 2]
        white, overlap = render(pts, width / 2)
        views = [aug(torch.cat([white[None, None].expand(1, 3, SIZE, SIZE), img], 0)) for _ in range(n_aug)]
        wf = None
        if face is not None:
            wf, _ = render(to_face(pts), width / 2 * SIZE / face[2], face_view=True)
            views += [aug(torch.cat([wf[None, None].expand(1, 3, SIZE, SIZE), face_img], 0)) for _ in range(n_face)]
        conv, fc = clip_feats(v, torch.cat(views, 0))
        sk, ph = slice(0, None, 2), slice(1, None, 2)

        def part(sel):
            f = sum(F.mse_loss(c[sk][sel], c[ph][sel]) for c in conv)
            return f, F.cosine_similarity(fc[sk][sel], fc[ph][sel]).mean()
        form, sim = part(slice(0, n_aug))
        loss = form + 0.1 * (1 - sim)
        if face is not None:
            ff, sf = part(slice(n_aug, n_aug + n_face))
            loss = loss + FACE_W * (ff + 0.1 * (1 - sf))
        if overlap_w and overlap is not None:
            loss = loss + overlap_w * overlap.mean()
        if ident is not None:
            idl = ident(wf if wf is not None else white)
            if id_w:
                loss = loss + id_w * idl
            acc_id = acc_id + idl.detach()
        acc_form, acc_sim, acc_loss, n_acc = acc_form + form.detach(), acc_sim + sim.detach(), acc_loss + loss.detach(), n_acc + 1
        opt.zero_grad()
        loss.backward()
        opt.step()
        with torch.no_grad():
            param.clamp_(0, SIZE)
        if it % every == 0 or it == iters:
            f, si, lo, di = (float(acc_form) / n_acc, float(acc_sim) / n_acc, float(acc_loss) / n_acc,
                             float(acc_id) / n_acc)
            acc_form = acc_sim = acc_loss = acc_id = 0.0
            n_acc = 0
            if progress:
                progress(it, param.detach()[index], {"form": f, "sim": si, "loss": lo, "id": di})
            if patience:
                if lo < best * (1 - 0.002):
                    best, best_it = lo, it
                elif it - best_it >= patience and it >= 2 * patience:
                    break
    return param.detach()[index], it


# --------------------------------------------------------------------------- Porträt

def _crop(img, aspect):
    """Gleicher Zuschnitt und gleiche Arbeitsauflösung wie oneline.make."""
    faces = oneline.detect_faces(img)
    crop, face_box = oneline.portrait_crop(img, aspect, faces)
    s = 768 / max(crop.shape[:2])
    small = cv2.resize(crop, (max(8, round(crop.shape[1] * s)), max(8, round(crop.shape[0] * s))), interpolation=cv2.INTER_AREA)
    eyes = lm5 = None
    if faces and face_box is not None:
        off = np.asarray(face_box[:2]) - faces[0]["box"][:2]
        lm5 = (np.asarray(faces[0]["landmarks"][:5], np.float64) + off) * s
        eyes = lm5[:2]
        face_box = [v * s for v in face_box]
    return small, face_box, eyes, lm5


def make(img, device, strokes=64, iters=2000, pen_mm=0.5, height_mm=87.0, width_mm=None, remove_bg=True, seed=0,
         aspect=0.8, progress=None, cancelled=None, start="saliency", paper=False, draft_points=2200, id_w=0.0,
         id_track=False):
    """Foto -> CLIPasso-Skizze im selben Zuschnitt und Format wie oneline.make (eine Variante mit Stiftheben).
    start: "saliency" (Zufallspunkte wie im Paper) oder "draft" (Porträt mit Stiftheben verfeinern);
    paper=True: Grundverfahren ohne Verbesserungen. progress(dict) erhält Zwischenstände im Porträt-Format.
    id_w > 0: Versuch mit Identitätsziel (ArcFace) zusätzlich zu CLIP; id_track: Identitätsziel nur mitmessen."""
    t0 = time.perf_counter()
    report = progress or (lambda d: None)
    report({"stage": "Gesicht finden …"})
    small, face_box, eyes, lm5 = _crop(img, aspect)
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

    def tensor(bgr):
        rgb = cv2.cvtColor(cv2.resize(bgr, (SIZE, SIZE), interpolation=cv2.INTER_AREA), cv2.COLOR_BGR2RGB)
        return torch.from_numpy(rgb).float().div(255).permute(2, 0, 1)[None].to(device)
    x = tensor(sq)
    k = SIZE / S                                                         # Porträt-Pixel -> 224er-Koordinaten
    face = face_img = None
    if not paper and face_box is not None:
        fx, fy, fw, fh = face_box
        side = 1.15 * max(fw, fh)
        cx, cy = fx + fw / 2 + ox, fy + fh / 2 + oy
        x0, y0 = int(max(0, cx - side / 2)), int(max(0, cy - side / 2))
        side = int(min(side, S - x0, S - y0))
        face, face_img = (x0 * k, y0 * k, side * k), tensor(sq[y0:y0 + side, x0:x0 + side])

    init = fixed = None
    owner, keep_polys = None, []
    if start == "draft":
        report({"stage": "Entwurf mit Stiftheben …"})
        import refine
        r = oneline.make(img, device, counts=(draft_points,), style="penlift", pen_mm=pen_mm, height_mm=height_mm,
                         width_mm=width_mm, seed=seed, aspect=aspect, remove_bg=remove_bg)
        if (r["w"], r["h"]) != (W, H):
            raise ValueError("Zuschnitt des Entwurfs weicht ab")
        keep = refine.build_target(small, oneline.face_parse(small, device), pen_px, eyes)["keep"]
        points, index, owner, fixed = [], [], [], []
        for j, q in enumerate(np.asarray(p, np.float64) for p in r["variants"][0]["polys"]):
            inside = keep[np.clip(q[:, 1].astype(int), 0, H - 1), np.clip(q[:, 0].astype(int), 0, W - 1)].mean()
            q224 = (q + (ox, oy)) * k
            if inside >= 0.5:                                            # Augen, Mund, Brauen: unverändert
                keep_polys.append(q)
                fixed.append(segments_as_cubics(q224))
            else:
                prev = None                                              # Endpunkt des vorigen Stücks teilen
                for piece in split_poly(q224, PIECE):
                    c = fit_cubic(piece)
                    if prev is None:
                        points.append(c[0])
                        prev = len(points) - 1
                    points.extend(c[1:])
                    index.append([prev, len(points) - 3, len(points) - 2, len(points) - 1])
                    prev = len(points) - 1
                    owner.append(j)
        init = (np.asarray(points), np.asarray(index)) if index else None
        fixed = np.vstack(fixed) if fixed else None
        owner = np.asarray(owner)

    def to_frame(pts):
        pts = pts.detach().float().cpu().numpy()
        if owner is None:
            return [(np.asarray(q) * S / SIZE - (ox, oy)).round(2).tolist() for q in clipdraw.sample_polylines(torch.from_numpy(pts))]
        # Stücke desselben Entwurf-Strichs wieder zu einem Strich zusammensetzen (ein Stiftheben je Strich)
        out = []
        for j in np.unique(owner):
            seq = [sample_cubic(c, 3 * k) / k - (ox, oy) for c in pts[owner == j]]      # etwa alle 3 Porträt-Pixel
            line = np.vstack([seq[0]] + [s[1:] for s in seq[1:]])
            out.append(line.round(2).tolist())
        return out + [q.round(2).tolist() for q in keep_polys]

    report({"stage": "Lade CLIP RN101 …"})
    v = load_rn101(device)
    ident = None
    if (id_w or id_track) and lm5 is not None:
        lm224 = (lm5 + (ox, oy)) * k
        if face is not None:                                             # in Koordinaten der Gesichtsansicht
            ident = Identity(load_arcface(device), (lm224 - face[:2]) * (SIZE / face[2]), face_img, device, seed=seed)
        else:
            ident = Identity(load_arcface(device), lm224, x, device, seed=seed)
    history = []                                                         # [Schritt, Zielgröße, Ähnlichkeit]

    def on_step(it, pts, mt):
        history.append([it, round(mt["loss"], 5), round(mt["sim"], 4), round(mt["id"], 4)])
        report({"stage": "Skizze entsteht …", "iter": it, "total": iters, "polys": to_frame(pts), "w": W, "h": H,
                "metrics": {"form": round(mt["form"], 5), "sim": round(mt["sim"], 4), "loss": round(mt["loss"], 5),
                            "history": history}})

    report({"stage": "Skizze entsteht …", "iter": 0, "total": iters})
    pts, done = sketch(v, x, int(strokes), int(iters), device, seed=seed, width=pen_px * k, progress=on_step,
                       cancelled=cancelled, init=init, fixed=fixed, face=face, face_img=face_img,
                       overlap_w=0.0 if paper else OVERLAP_W, patience=None if paper else 200,
                       lr=0.3 if start == "draft" else 1.0, fast=not paper, ident=ident, id_w=float(id_w))
    polys = [p for p in to_frame(pts) if len(p) >= 2]
    secs = time.perf_counter() - t0
    variant = {"points": len(polys), "strokes": len(polys), "style": "clipasso", "start": start, "pen_lift": True, "polys": polys,
               "length_px": round(sum(vision.poly_len(p) for p in polys), 1), "jumps": 0, "jump_px": 0.0,
               "pen_px": round(pen_px, 3), "t_stipple": 0.0, "t_tsp": round(secs, 2), "steps": done,
               "id_w": float(id_w), "history": history,
               "preview": vision.encode_image(oneline.render_strokes([np.asarray(p) for p in polys], W, H, width=pen_px),
                                              "png", max_dim=900)}
    return {"variants": [variant], "w": W, "h": H, "face": face_box is not None, "timings": {"clipasso": round(secs, 2)},
            "photo": vision.encode_image(small, "jpg", 88, 900), "ms": round(secs * 1000)}
