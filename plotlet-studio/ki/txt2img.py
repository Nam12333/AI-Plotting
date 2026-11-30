"""Text -> Bild mit Stable Diffusion Turbo (wenige Schritte, schnell auf der Grafikkarte).

Die Bilder werden als Linienzeichnung angefordert und danach mit der normalen Linien-Pipeline
(vision.py / lineart.py) in Plotter-Linien umgewandelt. Modell: stabilityai/sd-turbo (ca. 2,5 GB,
wird beim ersten Aufruf nach ki/models geladen). Lizenz siehe Modellseite auf Hugging Face."""
import threading

import numpy as np
import torch

from paths import MODELS_DIR

MODEL_ID = "stabilityai/sd-turbo"

# Stil-Vorlagen: {p} = Text des Nutzers. Ein leichtes Guidance mit negativem Prompt hält Schraffur und Hintergrund klein.
STYLES = {
    "line": ("Linienzeichnung", "simple minimalist line art of {p}, full body, few clean black lines, thin outline only, "
             "isolated on plain white background, lots of empty space"),
    "doodle": ("Doodle", "a cute simple doodle of {p}, full body, black marker outline, isolated on white paper, minimal details"),
    "comic": ("Comic", "coloring book page of {p}, full body, simple bold black outlines, isolated, plain white background, "
              "no shading, no texture"),
    "sketch": ("Skizze", "a loose pen sketch of {p}, expressive black ink strokes, hand drawn, white paper background, no color"),
}
NEGATIVE = "hatching, shading, texture, crosshatch, background, scenery, frame, border, color, gray, photo, text, watermark"

_pipe = None
_lock = threading.Lock()


def _load(device):
    global _pipe
    with _lock:
        if _pipe is not None:
            return _pipe
        from diffusers import AutoPipelineForText2Image
        kw = {"cache_dir": str(MODELS_DIR)}
        if device.type == "cuda":
            kw.update(dtype=torch.float16, variant="fp16")
        pipe = AutoPipelineForText2Image.from_pretrained(MODEL_ID, **kw)
        pipe = pipe.to(device)
        pipe.set_progress_bar_config(disable=True)
        _pipe = pipe
        return pipe


def is_cached():
    try:
        from huggingface_hub import try_to_load_from_cache
        r = try_to_load_from_cache(MODEL_ID, "model_index.json", cache_dir=str(MODELS_DIR))
        return isinstance(r, str)
    except Exception:
        return False


def generate(prompt: str, style: str, n: int, seed: int, steps: int, device, size: int = 512, guidance: float = 2.0):
    """Liefert n Bilder (BGR, numpy) für den Text."""
    prompt = (prompt or "").strip()
    if not prompt:
        raise ValueError("Bitte beschreiben, was gezeichnet werden soll")
    tmpl = STYLES.get(style, STYLES["line"])[1]
    full = tmpl.format(p=prompt)
    pipe = _load(device)
    n = int(np.clip(n, 1, 8))
    steps = int(np.clip(steps, 1, 8))
    kw = {"negative_prompt": [NEGATIVE] * n} if guidance > 1 else {}
    gens = [torch.Generator(device=device.type).manual_seed(int(seed) + i) for i in range(n)]
    with _lock, torch.inference_mode():
        out = pipe(prompt=[full] * n, num_inference_steps=steps, guidance_scale=float(guidance),
                   height=size, width=size, generator=gens, **kw).images
    imgs = []
    for im in out:
        a = np.asarray(im.convert("RGB"))[:, :, ::-1].copy()
        imgs.append(a)
    return imgs, full
