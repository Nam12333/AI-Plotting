"""Plotlet Upload-Dienst (Google Cloud Run).

Besucher laden über die Website ein Selfie hoch und bekommen eine Nummer + Statusanzeige.
Der Laptop am Stand holt die Fotos mit dem Betreiber-Schlüssel ab („Eingang“), lässt das Porträt zeichnen
und meldet den Status zurück. Fotos werden nach dem Plotten gelöscht, alles andere nach RETENTION_HOURS.

Umgebungsvariablen:
  OPERATOR_TOKEN   Betreiber-Schlüssel für den Eingang (Pflicht)
  BUCKET           Google-Cloud-Storage-Bucket (ohne: lokaler Ordner DATA_DIR, nur zum Testen)
  EVENT_NAME       Anzeigename, z. B. „KI-Con 2026“
  RETENTION_HOURS  Daten spätestens nach so vielen Stunden löschen (Standard 24)
  PUBLIC_URL       Adresse für den QR-Code (Standard: die aufgerufene Adresse)
"""
import base64
import io
import json
import os
import random
import secrets
import threading
import time
import uuid
from collections import defaultdict, deque
from pathlib import Path

from fastapi import FastAPI, Header, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, Response
from PIL import Image, ImageOps
from pydantic import BaseModel

TOKEN = os.environ.get("OPERATOR_TOKEN", "")
BUCKET = os.environ.get("BUCKET", "")
EVENT = os.environ.get("EVENT_NAME", "KI-Con 2026")
RETENTION_H = float(os.environ.get("RETENTION_HOURS", "24"))
PUBLIC_URL = os.environ.get("PUBLIC_URL", "")
HERE = Path(__file__).resolve().parent

app = FastAPI(title="Plotlet Upload", docs_url=None, redoc_url=None, openapi_url=None)
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["GET", "POST", "DELETE"],
                   allow_headers=["Content-Type", "X-Token"])


# --------------------------------------------------------------------------- Speicher

class LocalStore:
    def __init__(self, root):
        self.root = Path(root)
        self.root.mkdir(parents=True, exist_ok=True)

    def _p(self, key):
        p = (self.root / key).resolve()
        if self.root.resolve() not in p.parents:
            raise ValueError("ungültiger Schlüssel")
        return p

    def put(self, key, data: bytes, ctype="application/octet-stream"):
        p = self._p(key)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(data)

    def get(self, key):
        p = self._p(key)
        return p.read_bytes() if p.exists() else None

    def delete(self, key):
        p = self._p(key)
        if p.exists():
            p.unlink()

    def list(self, prefix):
        d = self._p(prefix)
        return [f"{prefix}{f.name}" for f in d.iterdir()] if d.exists() else []


class GcsStore:
    def __init__(self, bucket):
        from google.cloud import storage
        self.b = storage.Client().bucket(bucket)

    def put(self, key, data: bytes, ctype="application/octet-stream"):
        self.b.blob(key).upload_from_string(data, content_type=ctype)

    def get(self, key):
        blob = self.b.blob(key)
        try:
            return blob.download_as_bytes()
        except Exception:
            return None

    def delete(self, key):
        try:
            self.b.blob(key).delete()
        except Exception:
            pass

    def list(self, prefix):
        return [b.name for b in self.b.list_blobs(prefix=prefix)]


store = GcsStore(BUCKET) if BUCKET else LocalStore(os.environ.get("DATA_DIR", HERE / "data"))
lock = threading.Lock()


def load_meta(item_id):
    raw = store.get(f"items/{item_id}.json")
    return json.loads(raw) if raw else None


def save_meta(m):
    store.put(f"items/{m['id']}.json", json.dumps(m).encode(), "application/json")


def delete_images(item_id):
    store.delete(f"images/{item_id}.jpg")
    store.delete(f"thumbs/{item_id}.jpg")


def all_meta():
    out = []
    for key in store.list("items/"):
        if key.endswith(".json"):
            m = load_meta(key[len("items/"):-5])
            if m:
                out.append(m)
    return out


def purge(items=None):
    """Alles löschen, was älter als RETENTION_HOURS ist (Bewertungen sind anonym und bleiben)."""
    now = time.time()
    keep = []
    for m in items if items is not None else all_meta():
        if now - m["created"] > RETENTION_H * 3600:
            delete_images(m["id"])
            store.delete(f"drawings/{m['id']}.svg")
            store.delete(f"items/{m['id']}.json")
        else:
            keep.append(m)
    return keep


# --------------------------------------------------------------------------- Schutz

def operator(token: str):
    if not TOKEN:
        raise HTTPException(503, "OPERATOR_TOKEN ist auf dem Server nicht gesetzt")
    if not token or not secrets.compare_digest(token, TOKEN):
        raise HTTPException(401, "Betreiber-Schlüssel fehlt oder ist falsch")


_hits = defaultdict(deque)


def rate_limit(ip, limit=6, window=600):
    q = _hits[ip]
    now = time.time()
    while q and now - q[0] > window:
        q.popleft()
    if len(q) >= limit:
        raise HTTPException(429, "Zu viele Uploads – bitte später noch einmal versuchen")
    q.append(now)


def client_ip(request: Request):
    fwd = request.headers.get("x-forwarded-for", "")
    return fwd.split(",")[0].strip() if fwd else (request.client.host if request.client else "?")


# --------------------------------------------------------------------------- Besucher

@app.get("/")
def page():
    return FileResponse(HERE / "static" / "index.html", headers={"Cache-Control": "no-cache"})


@app.get("/api/info")
def info():
    return {"event": EVENT, "retention_hours": RETENTION_H}


class UploadReq(BaseModel):
    image: str
    name: str = ""
    consent: bool = False


@app.post("/api/upload")
def upload(req: UploadReq, request: Request):
    if not req.consent:
        raise HTTPException(400, "Bitte der Verarbeitung des Fotos zustimmen")
    rate_limit(client_ip(request))
    data = req.image.split(",", 1)[-1]
    if len(data) > 12_000_000:
        raise HTTPException(413, "Das Foto ist zu groß")
    try:
        im = Image.open(io.BytesIO(base64.b64decode(data)))
        im = ImageOps.exif_transpose(im).convert("RGB")    # Handy-Drehung übernehmen
    except Exception:
        raise HTTPException(400, "Das ist kein lesbares Foto")
    if min(im.size) < 200:
        raise HTTPException(400, "Das Foto ist zu klein")
    im.thumbnail((1600, 1600))
    buf = io.BytesIO()
    im.save(buf, "JPEG", quality=88)          # neu kodiert: entfernt Metadaten wie GPS-Ort
    th = im.copy()
    th.thumbnail((240, 240))
    tbuf = io.BytesIO()
    th.save(tbuf, "JPEG", quality=80)
    with lock:
        items = purge()
        used = {m["code"] for m in items}
        code = next((c for c in random.sample(range(100, 1000), 900) if str(c) not in used), str(random.randint(1000, 9999)))
        m = {"id": uuid.uuid4().hex, "code": str(code), "name": req.name.strip()[:30], "created": time.time(),
             "updated": time.time(), "status": "neu", "secret": secrets.token_urlsafe(12)}
        store.put(f"images/{m['id']}.jpg", buf.getvalue(), "image/jpeg")
        store.put(f"thumbs/{m['id']}.jpg", tbuf.getvalue(), "image/jpeg")
        save_meta(m)
    return {"id": m["id"], "code": m["code"], "secret": m["secret"]}


@app.get("/api/status/{item_id}")
def status(item_id: str, s: str = ""):
    m = load_meta(item_id) if item_id.isalnum() else None
    if not m or not secrets.compare_digest(s, m["secret"]):
        return {"status": "weg"}
    return {"status": m["status"], "code": m["code"], "name": m["name"],
            "drawing": bool(m.get("drawing")), "rated": bool(m.get("rated"))}


def _visitor(item_id, s):
    m = load_meta(item_id) if item_id.isalnum() else None
    if not m or not secrets.compare_digest(s, m["secret"]):
        raise HTTPException(404, "nicht gefunden")
    return m


@app.get("/api/drawing/{item_id}")
def drawing(item_id: str, s: str = ""):
    """Digitale Kopie der Zeichnung (nur Linien, kein Foto)."""
    _visitor(item_id, s)
    raw = store.get(f"drawings/{item_id}.svg")
    if not raw:
        raise HTTPException(404, "noch keine Zeichnung")
    return Response(raw, media_type="image/svg+xml", headers={"Cache-Control": "private, max-age=3600"})


class RateReq(BaseModel):
    stars: int
    comment: str = ""


def _save_rating(stars, source, extra=None):
    r = {"stars": int(stars), "source": source, "time": round(time.time())}
    r.update(extra or {})
    store.put(f"ratings/{uuid.uuid4().hex}.json", json.dumps(r).encode(), "application/json")


@app.post("/api/rate/{item_id}")
def rate(item_id: str, req: RateReq, s: str = ""):
    if not 1 <= req.stars <= 5:
        raise HTTPException(400, "1 bis 5 Sterne")
    with lock:
        m = _visitor(item_id, s)
        if m.get("rated"):
            return {"ok": True, "already": True}
        m["rated"] = True
        save_meta(m)
    _save_rating(req.stars, "web" if m.get("kind", "upload") == "upload" else "kiosk-qr",
                 {"style": m.get("style", ""), "comment": req.comment.strip()[:200]})
    return {"ok": True}


@app.post("/api/status/{item_id}/cancel")
def cancel(item_id: str, s: str = ""):
    """Besucher zieht sein Foto zurück."""
    m = load_meta(item_id) if item_id.isalnum() else None
    if not m or not secrets.compare_digest(s, m["secret"]):
        raise HTTPException(404, "nicht gefunden")
    delete_images(item_id)
    store.delete(f"drawings/{item_id}.svg")
    store.delete(f"items/{item_id}.json")
    return {"ok": True}


@app.get("/qr.svg")
def qr(request: Request, path: str = ""):
    import segno
    url = PUBLIC_URL or str(request.base_url)
    if path:                                    # nur Links auf diese Website (z. B. Download-Seite)
        if not path.startswith("/") or path.startswith("//") or len(path) > 300:
            raise HTTPException(400, "ungültiger Pfad")
        url = url.rstrip("/") + path
    buf = io.BytesIO()
    segno.make(url, error="m").save(buf, kind="svg", scale=10, border=2, dark="#0b0d12", light="#ffffff")
    return Response(buf.getvalue(), media_type="image/svg+xml", headers={"Cache-Control": "no-cache"})


# --------------------------------------------------------------------------- Betreiber (Laptop am Stand)

@app.get("/api/inbox")
def inbox(x_token: str = Header("")):
    operator(x_token)
    with lock:
        items = purge()
    items = [m for m in items if m.get("kind", "upload") == "upload"]
    items.sort(key=lambda m: m["created"])
    # Ohne Vorschaubilder: die holt der Laptop einzeln und nur einmal (spart Datenverkehr bei der Abfrage alle 5 s)
    out = [{k: m[k] for k in ("id", "code", "name", "created", "status")} for m in items]
    return {"items": out, "event": EVENT}


@app.get("/api/thumb/{item_id}")
def thumb(item_id: str, x_token: str = Header("")):
    operator(x_token)
    raw = store.get(f"thumbs/{item_id}.jpg") if item_id.isalnum() else None
    if not raw:
        raise HTTPException(404, "kein Vorschaubild")
    return Response(raw, media_type="image/jpeg", headers={"Cache-Control": "private, max-age=86400"})


@app.get("/api/item/{item_id}")
def item(item_id: str, x_token: str = Header("")):
    operator(x_token)
    raw = store.get(f"images/{item_id}.jpg") if item_id.isalnum() else None
    if not raw:
        raise HTTPException(404, "Foto nicht mehr vorhanden")
    return {"image": "data:image/jpeg;base64," + base64.b64encode(raw).decode()}


class StatusReq(BaseModel):
    status: str


@app.post("/api/item/{item_id}/status")
def set_status(item_id: str, req: StatusReq, x_token: str = Header("")):
    operator(x_token)
    if req.status not in ("neu", "arbeit", "fertig"):
        raise HTTPException(400, "unbekannter Status")
    with lock:
        m = load_meta(item_id) if item_id.isalnum() else None
        if not m:
            raise HTTPException(404, "nicht gefunden")
        m["status"], m["updated"] = req.status, time.time()
        save_meta(m)
        if req.status == "fertig":
            delete_images(item_id)            # Foto wird nicht mehr gebraucht
    return {"ok": True}


class DrawingReq(BaseModel):
    svg: str
    style: str = ""


def _check_svg(svg):
    if len(svg) > 3_000_000 or not svg.lstrip().startswith("<svg") or "<script" in svg.lower():
        raise HTTPException(400, "ungültige Zeichnung")
    return svg.encode()


@app.post("/api/item/{item_id}/drawing")
def put_drawing(item_id: str, req: DrawingReq, x_token: str = Header("")):
    """Laptop am Stand legt die fertige Zeichnung ab -> Besucher kann sie auf der Statusseite herunterladen."""
    operator(x_token)
    with lock:
        m = load_meta(item_id) if item_id.isalnum() else None
        if not m:
            raise HTTPException(404, "nicht gefunden")
        store.put(f"drawings/{item_id}.svg", _check_svg(req.svg), "image/svg+xml")
        m["drawing"], m["style"] = True, req.style[:40]
        save_meta(m)
    return {"ok": True}


@app.post("/api/drawing")
def new_drawing(req: DrawingReq, x_token: str = Header("")):
    """Für Selfies direkt am Stand (ohne Upload): nur die Zeichnung ablegen, Download-Link für einen QR-Code."""
    operator(x_token)
    m = {"id": uuid.uuid4().hex, "code": "", "name": "", "created": time.time(), "updated": time.time(),
         "status": "fertig", "secret": secrets.token_urlsafe(12), "kind": "kiosk", "drawing": True, "style": req.style[:40]}
    store.put(f"drawings/{m['id']}.svg", _check_svg(req.svg), "image/svg+xml")
    save_meta(m)
    return {"id": m["id"], "secret": m["secret"], "path": f"/?d={m['id']}&s={m['secret']}"}


class KioskRating(BaseModel):
    stars: int
    style: str = ""
    variant: str = ""


@app.post("/api/rating")
def kiosk_rating(req: KioskRating, x_token: str = Header("")):
    operator(x_token)
    if not 1 <= req.stars <= 5:
        raise HTTPException(400, "1 bis 5 Sterne")
    _save_rating(req.stars, "kiosk", {"style": req.style[:40], "variant": req.variant[:40]})
    return {"ok": True}


@app.get("/api/ratings.csv")
def ratings_csv(x_token: str = Header("")):
    operator(x_token)
    rows = []
    for key in store.list("ratings/"):
        raw = store.get(key)
        if raw:
            rows.append(json.loads(raw))
    rows.sort(key=lambda r: r.get("time", 0))
    out = io.StringIO()
    out.write("zeit;sterne;quelle;stil;variante;kommentar\n")
    for r in rows:
        t = time.strftime("%Y-%m-%d %H:%M", time.localtime(r.get("time", 0)))
        com = str(r.get("comment", "")).replace(";", ",").replace("\n", " ")
        out.write(f"{t};{r.get('stars')};{r.get('source', '')};{r.get('style', '')};{r.get('variant', '')};{com}\n")
    return Response(out.getvalue().encode("utf-8-sig"), media_type="text/csv",
                    headers={"Content-Disposition": "attachment; filename=bewertungen.csv"})


@app.delete("/api/item/{item_id}")
def remove(item_id: str, x_token: str = Header("")):
    operator(x_token)
    if not item_id.isalnum():
        raise HTTPException(404, "nicht gefunden")
    delete_images(item_id)
    store.delete(f"drawings/{item_id}.svg")
    store.delete(f"items/{item_id}.json")
    return {"ok": True}


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=int(os.environ.get("PORT", 8080)))
