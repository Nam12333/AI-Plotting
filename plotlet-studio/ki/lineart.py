"""KI-Linienzeichnung aus Fotos.

Netz aus „Learning to generate line drawings that convey geometry and semantics“
(Chan, Durand, Isola 2022). Die Gewichte sk_model.pth (realistisch) und sk_model2.pth (grob)
liegen im Hugging-Face-Repo lllyasviel/Annotators und werden beim ersten Aufruf geladen."""
import threading

import cv2
import numpy as np
import torch
import torch.nn as nn

from paths import MODELS_DIR

norm_layer = nn.InstanceNorm2d


class ResidualBlock(nn.Module):
    def __init__(self, f):
        super().__init__()
        self.conv_block = nn.Sequential(
            nn.ReflectionPad2d(1), nn.Conv2d(f, f, 3), norm_layer(f), nn.ReLU(inplace=True),
            nn.ReflectionPad2d(1), nn.Conv2d(f, f, 3), norm_layer(f))

    def forward(self, x):
        return x + self.conv_block(x)


class Generator(nn.Module):
    def __init__(self, input_nc=3, output_nc=1, n_residual_blocks=3, sigmoid=True):
        super().__init__()
        self.model0 = nn.Sequential(nn.ReflectionPad2d(3), nn.Conv2d(input_nc, 64, 7), norm_layer(64), nn.ReLU(inplace=True))
        m1, f = [], 64
        for _ in range(2):
            m1 += [nn.Conv2d(f, f * 2, 3, stride=2, padding=1), norm_layer(f * 2), nn.ReLU(inplace=True)]
            f *= 2
        self.model1 = nn.Sequential(*m1)
        self.model2 = nn.Sequential(*[ResidualBlock(f) for _ in range(n_residual_blocks)])
        m3 = []
        for _ in range(2):
            m3 += [nn.ConvTranspose2d(f, f // 2, 3, stride=2, padding=1, output_padding=1), norm_layer(f // 2), nn.ReLU(inplace=True)]
            f //= 2
        self.model3 = nn.Sequential(*m3)
        m4 = [nn.ReflectionPad2d(3), nn.Conv2d(64, output_nc, 7)]
        if sigmoid:
            m4.append(nn.Sigmoid())
        self.model4 = nn.Sequential(*m4)

    def forward(self, x):
        return self.model4(self.model3(self.model2(self.model1(self.model0(x)))))


FILES = {"realistic": "sk_model.pth", "coarse": "sk_model2.pth"}
_models = {}
_lock = threading.Lock()


def _load(style, device):
    with _lock:
        if style in _models:
            return _models[style]
        from huggingface_hub import hf_hub_download
        path = hf_hub_download("lllyasviel/Annotators", FILES[style], cache_dir=str(MODELS_DIR))
        net = Generator(3, 1, 3)
        sd = torch.load(path, map_location="cpu", weights_only=True)
        if isinstance(sd, dict) and "state_dict" in sd:
            sd = sd["state_dict"]
        sd = {k.replace("module.", ""): v for k, v in sd.items()}
        net.load_state_dict(sd)
        net.eval().to(device)
        _models[style] = net
        return net


def is_cached(style="realistic"):
    try:
        from huggingface_hub import try_to_load_from_cache
        r = try_to_load_from_cache("lllyasviel/Annotators", FILES[style], cache_dir=str(MODELS_DIR))
        return isinstance(r, str)
    except Exception:
        return False


def line_map(img_bgr: np.ndarray, style: str, device, resolution: int = 1024) -> np.ndarray:
    """Foto -> Linienkarte 0..1 (1 = Strich) in Originalgröße."""
    net = _load(style, device)
    h, w = img_bgr.shape[:2]
    s = resolution / max(h, w)
    W, H = max(8, int(round(w * s / 8)) * 8), max(8, int(round(h * s / 8)) * 8)
    rgb = cv2.cvtColor(cv2.resize(img_bgr, (W, H), interpolation=cv2.INTER_AREA), cv2.COLOR_BGR2RGB)
    x = torch.from_numpy(rgb).float().div(255).permute(2, 0, 1)[None].to(device)
    with _lock, torch.no_grad():
        y = net(x)[0, 0].float().clamp(0, 1).cpu().numpy()
    # Das Netz liefert dunkle Linien auf weißem Grund; zur Sicherheit an der Helligkeit erkennen
    ink = 1 - y if y.mean() > 0.5 else y
    return cv2.resize(ink, (w, h), interpolation=cv2.INTER_LINEAR)
