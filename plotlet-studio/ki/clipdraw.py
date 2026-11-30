"""CLIPDraw für den Stiftplotter.

Bézier-Striche werden mit einem eigenen differenzierbaren Rasterizer (reines PyTorch, kein diffvg)
gezeichnet und per Gradientenabstieg so verschoben, dass CLIP das Bild möglichst gut zum Text
(und optional zu einem Vorlagenbild) passend findet. Nach Frans, Soros, Witkowski: „CLIPDraw“ (2021).
Für den Plotter: nur schwarze Striche mit fester Breite auf weißem Papier."""
import math
import threading

import cv2
import numpy as np
import torch
import torch.nn.functional as F
import torchvision.transforms as T
from torch.utils.checkpoint import checkpoint

from paths import MODELS_DIR

CLIP_MODELS = {
    "fast": ("ViT-B-32", "openai", "Schnell (ViT-B/32)"),
    "high": ("ViT-B-16", "openai", "Hoch (ViT-B/16)"),
    "max": ("ViT-L-14", "openai", "Maximal (ViT-L/14)"),
    "multi": ("xlm-roberta-base-ViT-B-32", "laion5b_s13b_b90k", "Mehrsprachig / Deutsch (XLM-R ViT-B/32)"),
}
_clip = {}
_clip_lock = threading.Lock()
OPENAI_MEAN = (0.48145466, 0.4578275, 0.40821073)
OPENAI_STD = (0.26862954, 0.26130258, 0.27577711)


def get_clip(key, device):
    with _clip_lock:
        if key in _clip:
            return _clip[key]
        import open_clip
        _clip.clear()                    # immer nur ein Modell im Grafikspeicher halten
        if device.type == "cuda":
            torch.cuda.empty_cache()
        name, pre, _ = CLIP_MODELS[key]
        model, _, _ = open_clip.create_model_and_transforms(name, pretrained=pre, device=device, cache_dir=str(MODELS_DIR))
        model.eval()
        for p in model.parameters():
            p.requires_grad_(False)
        tok = open_clip.get_tokenizer(name)
        size = model.visual.image_size
        size = size[0] if isinstance(size, (tuple, list)) else int(size)
        cfg = getattr(model.visual, "preprocess_cfg", None) or {}
        mean = tuple(cfg.get("mean", OPENAI_MEAN))
        std = tuple(cfg.get("std", OPENAI_STD))
        _clip[key] = (model, tok, size, mean, std)
        return _clip[key]


# --------------------------------------------------------------------------- Rasterizer

def _alpha(a, b, grid, half_w, soft):
    """Deckung eines Strich-Bündels: a, b [s, m, 2] Segmente, grid [P, 2] -> [s, P]"""
    ab = b - a
    ap = grid[None, None] - a[:, :, None]
    denom = (ab * ab).sum(-1, keepdim=True).clamp_min(1e-6)
    t = ((ap * ab[:, :, None]).sum(-1) / denom).clamp(0, 1)
    diff = ap - t[..., None] * ab[:, :, None]
    d2 = (diff * diff).sum(-1).min(1).values
    d = torch.sqrt(d2 + 1e-6)
    return torch.sigmoid((half_w - d) / soft)


class Renderer:
    def __init__(self, size, device, samples=12):
        ys, xs = torch.meshgrid(torch.arange(size, device=device), torch.arange(size, device=device), indexing="ij")
        self.grid = torch.stack([xs, ys], -1).reshape(-1, 2).float() + 0.5
        self.size = size
        t = torch.linspace(0, 1, samples, device=device)
        self.B = torch.stack([(1 - t) ** 3, 3 * (1 - t) ** 2 * t, 3 * (1 - t) * t ** 2, t ** 3], 1)

    def curves(self, pts):
        """pts [S, 3n+1, 2] -> abgetastete Kurven [S, n*K, 2]"""
        S, N, _ = pts.shape
        n = (N - 1) // 3
        segs = torch.stack([pts[:, 3 * i:3 * i + 4] for i in range(n)], 1)   # [S, n, 4, 2]
        c = torch.einsum("kj,snjd->snkd", self.B, segs)
        return c.reshape(S, -1, 2)

    def render(self, pts, half_w, soft=0.5, chunk=16):
        poly = self.curves(pts)
        logs = torch.zeros(self.grid.shape[0], device=pts.device)
        for i in range(0, poly.shape[0], chunk):
            c = poly[i:i + chunk]
            a = checkpoint(_alpha, c[:, :-1], c[:, 1:], self.grid, half_w, soft, use_reentrant=False)
            logs = logs + torch.log1p(-a.clamp(max=0.995)).sum(0)
        return torch.exp(logs).reshape(self.size, self.size)       # 1 = weiß, 0 = Tinte


def sample_polylines(pts, per_segment=20):
    """Kontrollpunkte -> Polylinien zum Plotten (Liste von [[x, y], ...])"""
    pts = pts.detach().float().cpu()
    S, N, _ = pts.shape
    n = (N - 1) // 3
    t = torch.linspace(0, 1, per_segment)
    B = torch.stack([(1 - t) ** 3, 3 * (1 - t) ** 2 * t, 3 * (1 - t) * t ** 2, t ** 3], 1)
    out = []
    for s in range(S):
        line = []
        for i in range(n):
            seg = B @ pts[s, 3 * i:3 * i + 4]
            line.extend(seg[(1 if i else 0):].tolist())
        out.append([[round(x, 2), round(y, 2)] for x, y in line])
    return out


# --------------------------------------------------------------------------- Optimierung

def _prep_ref(img_bgr, size, device):
    h, w = img_bgr.shape[:2]
    m = min(h, w)
    crop = img_bgr[(h - m) // 2:(h - m) // 2 + m, (w - m) // 2:(w - m) // 2 + m]
    rgb = cv2.cvtColor(cv2.resize(crop, (size, size), interpolation=cv2.INTER_AREA), cv2.COLOR_BGR2RGB)
    return torch.from_numpy(rgb).float().div(255).permute(2, 0, 1)[None].to(device)


def run(params, device, progress, cancelled, ref_img=None):
    """params: prompt, negative, model, strokes, segments, iterations, width, seed, ref_weight, shape_weight"""
    prompt = (params.get("prompt") or "").strip()
    if not prompt and ref_img is None:
        raise ValueError("Bitte einen Text eingeben (oder ein Vorlagenbild verwenden)")
    key = params.get("model", "fast")
    if key not in CLIP_MODELS:
        key = "fast"
    progress({"stage": "Lade CLIP-Modell " + CLIP_MODELS[key][2] + " …"})
    model, tok, size, mean, std = get_clip(key, device)

    strokes = int(np.clip(params.get("strokes", 48), 1, 256))
    segs = int(np.clip(params.get("segments", 2), 1, 4))
    iters = int(np.clip(params.get("iterations", 400), 10, 5000))
    width = float(np.clip(params.get("width", 1.6), 0.5, 8))
    seed = int(params.get("seed", 0) or 0)
    n_aug = int(np.clip(params.get("augs", 6), 1, 16))
    ref_w = float(params.get("ref_weight", 0.5)) if ref_img is not None else 0.0
    shape_w = float(params.get("shape_weight", 0.0)) if ref_img is not None else 0.0
    neg_w = 0.3

    g = torch.Generator().manual_seed(seed)
    # Startpunkte zufällig, jeder Strich als Kette kleiner Zufallsschritte (wie im CLIPDraw-Paper)
    start = torch.rand(strokes, 1, 2, generator=g) * size
    steps = (torch.rand(strokes, 3 * segs, 2, generator=g) - 0.5) * 0.1 * size
    pts = torch.cat([start, start + torch.cumsum(steps, 1)], 1).clamp(0, size).to(device)
    pts.requires_grad_(True)

    renderer = Renderer(size, device)
    use_amp = device.type == "cuda"
    with torch.no_grad(), torch.autocast(device.type, enabled=use_amp):
        feats = {}
        if prompt:
            # Mehrere Formulierungen mitteln: „cat“ allein ist für CLIP mehrdeutig (Foto? Wort? Logo?)
            texts = [prompt] if any(w in prompt.lower() for w in ("drawing", "sketch", "zeichnung", "skizze")) else                 [prompt, f"a drawing of {prompt}", f"a simple line drawing of {prompt}", f"a black ink sketch of {prompt}"]
            tf = F.normalize(model.encode_text(tok(texts).to(device)).float(), dim=-1)
            feats["text"] = F.normalize(tf.mean(0, keepdim=True), dim=-1)
        neg = (params.get("negative") or "").strip()
        if neg:
            feats["neg"] = F.normalize(model.encode_text(tok([neg]).to(device)).float(), dim=-1)
        ref = None
        if ref_img is not None:
            ref = _prep_ref(ref_img, size, device)
            feats["ref"] = F.normalize(model.encode_image(T.Normalize(mean, std)(ref)).float(), dim=-1)
            ref_gray = ref.mean(1, keepdim=True)
            ref_small = F.interpolate(ref_gray, size=(size // 4, size // 4), mode="area")

    aug = T.Compose([
        T.RandomPerspective(fill=1, p=1, distortion_scale=0.5),
        T.RandomResizedCrop(size, scale=(0.7, 0.9), antialias=True),
        T.Normalize(mean, std),
    ])
    opt = torch.optim.Adam([pts], lr=1.0)
    sched = torch.optim.lr_scheduler.LambdaLR(opt, lambda i: 0.25 + 0.75 * 0.5 * (1 + math.cos(math.pi * i / iters)))
    best = None
    progress({"stage": "Optimiere Striche …", "total": iters})
    for it in range(iters):
        if cancelled():
            break
        img = renderer.render(pts, width / 2)
        img3 = img[None, None].repeat(1, 3, 1, 1)
        batch = torch.cat([aug(img3) for _ in range(n_aug)])
        with torch.autocast(device.type, enabled=use_amp):
            f = model.encode_image(batch)
        f = F.normalize(f.float(), dim=-1)
        loss = torch.zeros((), device=device)
        score = 0.0
        if "text" in feats:
            sim = (f @ feats["text"].T).mean()
            loss = loss - sim
            score = float(sim)
        if "neg" in feats:
            loss = loss + neg_w * (f @ feats["neg"].T).mean()
        if "ref" in feats and ref_w > 0:
            rs = (f @ feats["ref"].T).mean()
            loss = loss - ref_w * rs
            if "text" not in feats:
                score = float(rs)
        if shape_w > 0:
            small = F.interpolate(img[None, None], size=(size // 4, size // 4), mode="area")
            loss = loss + shape_w * F.mse_loss(small, ref_small)
        opt.zero_grad(set_to_none=True)
        loss.backward()
        opt.step()
        sched.step()
        with torch.no_grad():
            pts.clamp_(0, size)
        if it % 10 == 0 or it == iters - 1:
            best = sample_polylines(pts)
            progress({"iter": it + 1, "total": iters, "score": round(score, 4), "loss": round(float(loss), 4),
                      "polys": best, "size": size})
    return {"polys": sample_polylines(pts), "size": size}
