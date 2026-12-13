"""Plotlet Studio – KI-Server.

Liefert die Web-App aus (wie start.bat) und stellt unter /api die rechenintensiven Funktionen bereit:
  /api/status      Grafikkarte, Modelle
  /api/detect      Papier/Karte im Kamerabild finden
  /api/vectorize   Foto -> Polylinien (Scan 2D, Modell zeichnen)
  /api/clipdraw    Text -> Zeichnung (läuft im Hintergrund, Fortschritt über /api/task/<id>)
  /api/check       Kamerabild mit den gezeichneten Linien vergleichen (fehlende Linien, Versatz)

Start: start-ki.bat  oder  python ki/server.py [--port 8000] [--host 127.0.0.1]"""
import argparse
import secrets
import threading
import time
import traceback
import uuid
from typing import Optional

import cv2
import numpy as np
import torch
import uvicorn
from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

import clipdraw
import duet
import lineart
import oneline
import txt2img
import vision
from paths import APP_DIR, KI_DIR

DEVICE = torch.device("cuda" if torch.cuda.is_available() else "cpu")
if DEVICE.type == "cuda":
    torch.backends.cudnn.benchmark = True
    torch.backends.cuda.matmul.allow_tf32 = True
    torch.backends.cudnn.allow_tf32 = True

app = FastAPI(title="Plotlet KI")
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])


@app.middleware("http")
async def protect_api(request: Request, call_next):
    # Zugangsschlüssel für /api (nur wenn der Server von außen erreichbar ist, siehe --host)
    if TOKEN and request.url.path.startswith("/api/") and request.method != "OPTIONS" and not _is_local(request):
        sent = request.headers.get("x-plotlet-token", "")
        if not secrets.compare_digest(sent, TOKEN):
            return JSONResponse({"detail": "Zugangsschlüssel fehlt oder ist falsch (Reiter KI → KI-Server)"}, status_code=401,
                                headers={"Access-Control-Allow-Origin": "*"})
    resp = await call_next(request)
    # Immer kurz beim Server nachfragen: sonst mischt der Browser nach einem Update alte und neue Dateien
    resp.headers["Cache-Control"] = "no-cache"
    return resp


TOKEN = ""


def _is_local(request: Request) -> bool:
    """Anfragen vom PC selbst brauchen keinen Schlüssel – außer sie kommen über einen Tunnel (weitergeleitet)."""
    host = request.client.host if request.client else ""
    forwarded = any(h in request.headers for h in ("x-forwarded-for", "cf-connecting-ip", "forwarded"))
    return host in ("127.0.0.1", "::1") and not forwarded


def fail(e: Exception):
    traceback.print_exc()
    raise HTTPException(status_code=400 if isinstance(e, ValueError) else 500, detail=str(e) or e.__class__.__name__)


# --------------------------------------------------------------------------- Status

@app.get("/api/status")
def status():
    gpu = None
    if DEVICE.type == "cuda":
        p = torch.cuda.get_device_properties(0)
        free, total = torch.cuda.mem_get_info()
        gpu = {"name": p.name, "vram_gb": round(total / 2 ** 30, 1), "free_gb": round(free / 2 ** 30, 1)}
    return {
        "ok": True, "device": DEVICE.type, "gpu": gpu, "torch": torch.__version__,
        "clip_models": {k: v[2] for k, v in clipdraw.CLIP_MODELS.items()},
        "lineart_cached": lineart.is_cached("realistic"),
        "txt2img_cached": txt2img.is_cached(),
        "task": _current_task_info(),
    }


# --------------------------------------------------------------------------- Papier finden

class DetectReq(BaseModel):
    image: str


@app.post("/api/detect")
def detect(req: DetectReq):
    try:
        img = vision.decode_image(req.image)
        quad, score = vision.detect_paper(img)
        if quad is None:
            return {"quad": None, "score": 0}
        h, w = img.shape[:2]
        qn = (quad / np.array([w, h], np.float32)).round(5).tolist()
        qw, qh = vision.quad_size(quad)
        return {"quad": qn, "score": round(float(score), 3), "aspect": round(float(qw) / max(float(qh), 1e-6), 4)}
    except Exception as e:
        fail(e)


# --------------------------------------------------------------------------- Foto -> Linien

class VectorizeReq(BaseModel):
    image: str
    method: str = "centerline"          # centerline | lineart | lineart_coarse | edges | outline
    quad: Optional[list] = None         # 4 Punkte (0..1): Bereich entzerren (Vogelperspektive)
    crop: Optional[list] = None         # [x0, y0, x1, y1] (0..1): nur ausschneiden
    aspect: Optional[float] = None      # Seitenverhältnis des entzerrten Bereichs (z. B. 1.414 für A-Formate)
    detail: float = 0.5                 # 0..1
    smooth: float = 1.0
    min_len: float = 0.012              # Mindestlänge als Anteil der langen Bildseite
    resolution: int = 1100              # Arbeitsauflösung (lange Seite)
    isolate: bool = False               # Objekt freistellen (GrabCut)
    outline: bool = False               # Umriss zusätzlich zeichnen
    invert: bool = False                # helle Linien auf dunklem Grund


@app.post("/api/vectorize")
def vectorize(req: VectorizeReq):
    try:
        t0 = time.time()
        img = vision.decode_image(req.image)
        h, w = img.shape[:2]
        res = int(np.clip(req.resolution, 300, 2400))
        if req.quad:
            q = np.asarray(req.quad, np.float32).reshape(4, 2) * np.array([w, h], np.float32)
            img = vision.rectify(img, vision.order_quad(q), max_dim=res, aspect=req.aspect)
        else:
            if req.crop:
                x0, y0, x1, y1 = req.crop
                x0, x1 = sorted((int(x0 * w), int(x1 * w)))
                y0, y1 = sorted((int(y0 * h), int(y1 * h)))
                if x1 - x0 > 8 and y1 - y0 > 8:
                    img = img[max(0, y0):y1, max(0, x0):x1]
            img = vision.limit_size(img, res)
            # Kleine Bilder (z. B. 512 px aus der Bild-KI) hochskalieren -> glattere Linien
            if max(img.shape[:2]) < 800:
                f = min(2.5, 1024 / max(img.shape[:2]))
                img = cv2.resize(img, None, fx=f, fy=f, interpolation=cv2.INTER_CUBIC)
        H, W = img.shape[:2]
        gray = vision.to_gray(img)
        if req.invert:
            gray = 255 - gray
            img = 255 - img
        detail = float(np.clip(req.detail, 0, 1))
        min_len = max(3.0, req.min_len * max(H, W))
        mask = vision.isolate_object(img) if req.isolate else None

        polys = []
        m = req.method
        # Nach dem Entzerren bleibt am Rand oft ein Streifen Tischkante stehen -> Randstreifen ignorieren
        border = max(4, int(0.012 * max(H, W))) if req.quad else 0

        def clean(ink):
            if border:
                ink = ink.copy()
                ink[:border] = 0; ink[-border:] = 0; ink[:, :border] = 0; ink[:, -border:] = 0
            return ink
        if m == "centerline":
            ink = vision.ink_map(cv2.GaussianBlur(gray, (0, 0), max(0.3, req.smooth * 0.7)))
            if mask is not None:
                ink = ink * (mask > 127)
            ink = clean(ink)
            polys = vision.vectorize_map(ink, 0.62 - 0.5 * detail, min_len)
        elif m in ("lineart", "lineart_coarse"):
            ink = lineart.line_map(img, "coarse" if m == "lineart_coarse" else "realistic", DEVICE, resolution=min(res, 1280))
            ink = vision.normalize_ink(ink)
            if req.smooth > 1.05:
                ink = cv2.GaussianBlur(ink, (0, 0), (req.smooth - 1) * 1.2)
            if mask is not None:
                ink = ink * (cv2.GaussianBlur(mask, (0, 0), 3) / 255.0)
            ink = clean(ink)
            polys = vision.vectorize_map(ink, 0.6 - 0.45 * detail, min_len, close=False)
        elif m == "edges":
            ink = vision.edge_map(gray, detail, req.smooth * 1.5)
            if mask is not None:
                ink = ink * (mask > 127)
            ink = clean(ink)
            polys = vision.vectorize_map(ink, 0.5, min_len, min_area=2, already_thin=True)
        elif m == "outline":
            sil = mask if mask is not None else vision.silhouette_mask(gray)
            ink = sil.astype(np.float32) / 255.0
            polys = vision.contour_polys(sil, min_len * 2, eps=0.8)
        else:
            raise ValueError("Unbekannte Methode: " + m)

        if req.outline and m != "outline":
            # Umriss nur vom freigestellten Hauptobjekt (Helligkeits-Trennung versagt bei unruhigem Hintergrund)
            sil = mask if mask is not None else vision.isolate_object(img)
            polys += vision.contour_polys(cv2.GaussianBlur(sil, (0, 0), 3), min_len * 3, eps=1.0, largest=True)

        preview = vision.ink_preview(ink, polys)
        return {
            "polys": polys, "w": W, "h": H,
            "preview": vision.encode_image(preview, "jpg", 85, 900),
            "photo": vision.encode_image(img, "jpg", 85, 1000),
            "ms": round((time.time() - t0) * 1000),
        }
    except Exception as e:
        fail(e)


# --------------------------------------------------------------------------- Eine-Linie-Porträt & Gesichtserkennung

class OneLineReq(BaseModel):
    image: str
    counts: list = [1500]          # Punkte je Variante (mehrere = mehrere Varianten)
    face_crop: bool = True
    remove_bg: bool = True
    gamma: float = 2.5             # höher = helle Flächen leerer, mehr Kontrast
    edge: float = 1.0              # Anteil der KI-Linienkarte (Augen, Mund, Konturen)
    cut: float = 0.4               # helle Töne ab hier ganz leer
    face_weight: float = 0.97      # Detail im Gesicht bündeln, Schultern laufen aus (0 = gleichmäßig)
    style: str = "features"        # features = Gesichtszüge als Linien (neu) · classic = Punkte-Labyrinth (TSP-Art)
    pen_mm: float = 0.5            # Stiftbreite (für maßstabsgetreue Schraffur und Vorschau)
    height_mm: float = 87.0        # Verfügbare Höhe des Porträtfelds
    width_mm: Optional[float] = Field(default=None, ge=1, allow_inf_nan=False)
    smooth: int = 0                # Chaikin-Glättung (0 = eckig, 1 = weicher, mehr Befehle)
    iters: int = 30
    seed: int = 0
    # Verbesserungsschleife (nur style="penlift", Standard aus): Rechenzeit-/Versuchslimit, Plotzeit-Limit in Minuten
    # (leer = nicht länger als der Entwurf) und die Plotter-Einstellungen der App für die Zeitschätzung
    refine: bool = False
    refine_seconds: float = 15.0
    refine_iters: int = 3000
    max_plot_min: Optional[float] = Field(default=None, gt=0, allow_inf_nan=False)
    plotter: Optional[dict] = None


@app.post("/api/oneline")
def one_line(req: OneLineReq):
    try:
        t0 = time.time()
        img = vision.limit_size(vision.decode_image(req.image), 2000)
        counts = [int(np.clip(c, 100, 20000)) for c in (req.counts or [1500])][:4]
        r = oneline.make(img, DEVICE, counts=counts, face_crop=req.face_crop, remove_bg=req.remove_bg,
                         gamma=float(np.clip(req.gamma, 0.5, 4)), edge=float(np.clip(req.edge, 0, 1.5)),
                         cut=float(np.clip(req.cut, 0, 0.8)), face_weight=float(np.clip(req.face_weight, 0, 1)),
                         smooth=int(np.clip(req.smooth, 0, 2)), iters=int(np.clip(req.iters, 1, 100)), seed=req.seed,
                         style=req.style if req.style in ("features", "classic", "penlift") else "features",
                         pen_mm=float(np.clip(req.pen_mm, 0.05, 3)),
                         height_mm=req.height_mm if req.width_mm is not None else float(np.clip(req.height_mm, 10, 400)),
                         width_mm=req.width_mm, refine=bool(req.refine),
                         refine_seconds=float(np.clip(req.refine_seconds, 0.5, 120)),
                         refine_iters=int(np.clip(req.refine_iters, 1, 100000)),
                         max_plot_min=req.max_plot_min, plotter=req.plotter)
        r["ms"] = round((time.time() - t0) * 1000)
        return r
    except Exception as e:
        fail(e)


class FaceReq(BaseModel):
    image: str                     # kleines Kamerabild (z. B. 640 px)


@app.post("/api/face")
def face(req: FaceReq):
    try:
        img = vision.decode_image(req.image)
        h, w = img.shape[:2]
        faces = oneline.detect_faces(img)
        # mouth_ratio = Mundbreite / Augenabstand: steigt beim Lächeln (der Browser vergleicht mit dem Ruhewert)
        return {"faces": [{"x": f["box"][0] / w, "y": f["box"][1] / h, "w": f["box"][2] / w, "h": f["box"][3] / h,
                           "mouth_ratio": f["mouth_ratio"], "score": f["score"]} for f in faces]}
    except Exception as e:
        fail(e)


# --------------------------------------------------------------------------- Mensch + KI zeichnen gemeinsam

class DuetReq(BaseModel):
    image: str                     # Kamerabild (von oben)
    corners: list                  # Kalibrierung: Ecken des Arbeitsbereichs (0..1)
    work_w: float
    work_h: float
    margin: float = 40
    steps_per_mm: float = 10.5
    pen_mm: float = 0.5
    prompt: str = ""
    strength: float = 0.65         # wie frei die KI mit der Skizze umgehen darf
    n: int = 4
    seed: int = 0


@app.post("/api/duet")
def duet_complete(req: DuetReq):
    try:
        t0 = time.time()
        frame = vision.decode_image(req.image)
        r = duet.complete(frame, req.corners, req.work_w, req.work_h, req.margin, req.prompt, DEVICE,
                          n=int(np.clip(req.n, 1, 6)), strength=req.strength, seed=req.seed, pen_mm=req.pen_mm,
                          steps_per_mm=req.steps_per_mm)
        r["ms"] = round((time.time() - t0) * 1000)
        return r
    except Exception as e:
        fail(e)


# --------------------------------------------------------------------------- Text -> Bild (Stable Diffusion Turbo)

class Txt2ImgReq(BaseModel):
    prompt: str
    style: str = "line"
    n: int = 4
    seed: int = 0
    steps: int = 4
    guidance: float = 2.0


@app.post("/api/txt2img")
def text_to_image(req: Txt2ImgReq):
    try:
        t0 = time.time()
        imgs, full = txt2img.generate(req.prompt, req.style, req.n, req.seed, req.steps, DEVICE, guidance=req.guidance)
        return {"images": [vision.encode_image(i, "jpg", 90, 1024) for i in imgs], "prompt": full,
                "ms": round((time.time() - t0) * 1000)}
    except Exception as e:
        fail(e)


# --------------------------------------------------------------------------- CLIPDraw (Hintergrund-Aufgabe)

_task = None
_task_lock = threading.Lock()


def _current_task_info():
    t = _task
    if not t:
        return None
    return {"id": t["id"], "status": t["status"], "iter": t.get("iter", 0), "total": t.get("total", 0)}


class ClipReq(BaseModel):
    prompt: str = ""
    negative: str = "text, letters, words, writing"
    model: str = "fast"
    strokes: int = 48
    segments: int = 2
    iterations: int = 400
    width: float = 1.6
    seed: int = 0
    augs: int = 6
    image: Optional[str] = None          # Vorlage (z. B. Kamerabild)
    ref_weight: float = 0.5
    shape_weight: float = 0.0


@app.post("/api/clipdraw")
def start_clipdraw(req: ClipReq):
    global _task
    with _task_lock:
        if _task and _task["status"] == "running":
            raise HTTPException(409, "Es läuft bereits eine Berechnung – erst abbrechen oder warten.")
        ref = vision.decode_image(req.image) if req.image else None
        t = {"id": uuid.uuid4().hex[:10], "status": "running", "stage": "Starte …", "iter": 0,
             "total": req.iterations, "polys": None, "size": 224, "error": None, "cancel": False,
             "t0": time.time()}
        _task = t

    def progress(d):
        t.update(d)

    def work():
        try:
            res = clipdraw.run(req.model_dump(), DEVICE, progress, lambda: t["cancel"], ref_img=ref)
            t.update(res)
            t["status"] = "cancelled" if t["cancel"] else "done"
        except Exception as e:
            traceback.print_exc()
            t["error"] = str(e) or e.__class__.__name__
            t["status"] = "error"
        finally:
            t["seconds"] = round(time.time() - t["t0"], 1)
            if DEVICE.type == "cuda":
                torch.cuda.empty_cache()

    threading.Thread(target=work, daemon=True).start()
    return {"id": t["id"]}


# --------------------------------------------------------------------------- CLIPasso-Porträt (Hintergrund-Aufgabe)

class ClipassoReq(BaseModel):
    image: str
    strokes: int = 64
    iterations: int = 2000
    pen_mm: float = 0.5
    height_mm: float = 87.0
    width_mm: Optional[float] = Field(default=None, ge=1, allow_inf_nan=False)
    remove_bg: bool = True
    seed: int = 0
    start: str = "saliency"        # saliency = freie Skizze · draft = Porträt mit Stiftheben verfeinern
    paper: bool = False            # True = Grundverfahren aus dem Paper ohne Verbesserungen (Vergleich)


@app.post("/api/clipasso")
def start_clipasso(req: ClipassoReq):
    """Porträt als CLIPasso-Skizze. Fortschritt und Zwischenstände über /api/task/<id>, Ergebnis dort unter
    "result" (gleiches Format wie /api/oneline)."""
    global _task
    if DEVICE.type != "cuda":
        raise HTTPException(400, "CLIPasso braucht eine NVIDIA-Grafikkarte (auf der CPU dauert eine Skizze Stunden).")
    with _task_lock:
        if _task and _task["status"] == "running":
            raise HTTPException(409, "Es läuft bereits eine Berechnung – erst abbrechen oder warten.")
        img = vision.limit_size(vision.decode_image(req.image), 2000)
        iters = int(np.clip(req.iterations, 50, 5000))
        t = {"id": uuid.uuid4().hex[:10], "status": "running", "stage": "Starte …", "iter": 0, "total": iters,
             "polys": None, "error": None, "cancel": False, "t0": time.time(), "result": None}
        _task = t

    def work():
        try:
            import clipasso
            t["result"] = clipasso.make(img, DEVICE, strokes=int(np.clip(req.strokes, 4, 256)), iters=iters,
                                        pen_mm=float(np.clip(req.pen_mm, 0.05, 3)), height_mm=req.height_mm,
                                        width_mm=req.width_mm, remove_bg=req.remove_bg, seed=req.seed,
                                        start=req.start if req.start in ("saliency", "draft") else "saliency",
                                        paper=bool(req.paper), progress=t.update, cancelled=lambda: t["cancel"])
            t["status"] = "cancelled" if t["cancel"] else "done"
        except Exception as e:
            traceback.print_exc()
            t["error"] = str(e) or e.__class__.__name__
            t["status"] = "error"
        finally:
            t["seconds"] = round(time.time() - t["t0"], 1)
            torch.cuda.empty_cache()

    threading.Thread(target=work, daemon=True).start()
    return {"id": t["id"]}


@app.get("/api/task/{tid}")
def task_status(tid: str, since: int = -1):
    t = _task
    if not t or t["id"] != tid:
        raise HTTPException(404, "Aufgabe nicht gefunden")
    out = {k: t.get(k) for k in ("id", "status", "stage", "iter", "total", "score", "loss", "size", "error", "seconds",
                                 "w", "h", "metrics")}
    out["elapsed"] = round(time.time() - t["t0"], 1)
    if t.get("iter", 0) != since or t["status"] != "running":
        out["polys"] = t.get("polys")
    if t["status"] != "running" and t.get("result"):
        out["result"] = t["result"]
    return out


@app.post("/api/task/{tid}/cancel")
def task_cancel(tid: str):
    t = _task
    if not t or t["id"] != tid:
        raise HTTPException(404, "Aufgabe nicht gefunden")
    t["cancel"] = True
    return {"ok": True}


# --------------------------------------------------------------------------- Überwachung

class CheckReq(BaseModel):
    image: str
    corners: list                        # 4 Punkte (0..1) des Arbeitsbereichs im Kamerabild
    work_w: float
    work_h: float
    steps_per_mm: float
    polys: list                          # bisher gezeichnete Linien in Schritten
    recent_from: Optional[int] = None
    tol_mm: float = 0.8
    min_gap_mm: float = 1.5
    pen_mm: float = 0.5
    sensitivity: float = 0.5
    search_mm: float = 3.0
    report_from: int = 0                 # fehlende Linien nur ab diesem Index melden
    alt_offsets_mm: Optional[list] = None   # früher erkannte Versätze (Schrittverlust), je Linie wird der passende gewählt


@app.post("/api/check")
def check(req: CheckReq):
    try:
        t0 = time.time()
        frame = vision.decode_image(req.image)
        r = vision.check_drawing(frame, req.corners, req.work_w, req.work_h, req.steps_per_mm, req.polys,
                                 recent_from=req.recent_from, tol_mm=req.tol_mm, min_gap_mm=req.min_gap_mm,
                                 pen_mm=req.pen_mm, sensitivity=req.sensitivity, search_mm=req.search_mm,
                                 report_from=req.report_from, alt_offsets_mm=req.alt_offsets_mm)
        r["ms"] = round((time.time() - t0) * 1000)
        return r
    except Exception as e:
        fail(e)


# --------------------------------------------------------------------------- Web-App

@app.api_route("/", methods=["GET", "HEAD"], include_in_schema=False)
@app.api_route("/index.html", methods=["GET", "HEAD"], include_in_schema=False)
def app_index():
    return FileResponse(APP_DIR / "index.html")


@app.api_route("/beamer.html", methods=["GET", "HEAD"], include_in_schema=False)
def beamer():
    return FileResponse(APP_DIR / "beamer.html")


# Nur öffentliche Verzeichnisse freigeben. Neben der Web-App liegen lokale Betriebsdaten.
for public_dir in ("css", "js", "docs"):
    app.mount(f"/{public_dir}", StaticFiles(directory=APP_DIR / public_dir, html=True), name=public_dir)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--host", default="127.0.0.1", help="0.0.0.0 = auch im Netzwerk erreichbar")
    ap.add_argument("--port", type=int, default=8000)
    ap.add_argument("--open", action="store_true", help="Browser öffnen, sobald der Server bereit ist")
    ap.add_argument("--token", default=None, help="Zugangsschlüssel für Zugriffe von anderen Geräten")
    a = ap.parse_args()
    global TOKEN
    remote = a.host not in ("127.0.0.1", "localhost", "::1")
    if a.token:
        TOKEN = a.token
    elif remote:
        # Von außen erreichbar -> Schlüssel Pflicht. Einmal erzeugen und in ki/zugang.txt merken.
        f = KI_DIR / "zugang.txt"
        if not f.exists():
            f.write_text(secrets.token_urlsafe(16), encoding="utf-8")
        TOKEN = f.read_text(encoding="utf-8").strip()
    if remote:
        print("Von anderen Geräten erreichbar. Zugangsschlüssel (im Laptop unter KI → KI-Server eintragen):")
        print("   ", TOKEN)
    url = f"http://{'localhost' if a.host in ('127.0.0.1', '0.0.0.0') else a.host}:{a.port}/"
    print(f"Plotlet KI-Server: {url}   (Beenden mit Strg+C)")
    print("Rechnet auf:", torch.cuda.get_device_name(0) if DEVICE.type == "cuda" else "CPU (langsam – keine CUDA-Grafikkarte gefunden)")
    if a.open:
        def opener():
            import socket
            import webbrowser
            for _ in range(100):
                try:
                    socket.create_connection(("127.0.0.1", a.port), timeout=0.5).close()
                    webbrowser.open(url)
                    return
                except OSError:
                    time.sleep(0.2)
        threading.Thread(target=opener, daemon=True).start()
    uvicorn.run(app, host=a.host, port=a.port, log_level="warning")


if __name__ == "__main__":
    main()
