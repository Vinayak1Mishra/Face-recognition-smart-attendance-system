"""Public, stateless playground. Nothing is stored: not the photos, not the embeddings.
The browser keeps the enrolled embeddings in memory and sends them back for each check."""
import time
from collections import defaultdict, deque

import numpy as np
from fastapi import APIRouter, HTTPException, Request

from ..schemas import PlaygroundEmbedIn, PlaygroundVerifyIn
from ..services import face_engine as fe

router = APIRouter(prefix="/playground", tags=["playground"])

_hits: dict[str, deque] = defaultdict(deque)
LIMIT, WINDOW = 90, 60.0     # per IP per minute, best effort (each serverless instance counts on its own)


def _limit(request: Request):
    ip = (request.headers.get("x-forwarded-for") or (request.client.host if request.client else "?")).split(",")[0].strip()
    now = time.time()
    q = _hits[ip]
    while q and q[0] < now - WINDOW:
        q.popleft()
    if len(q) >= LIMIT:
        raise HTTPException(429, "Slow down a little and try again in a minute.")
    q.append(now)
    if len(_hits) > 2000:
        for k in [k for k, v in _hits.items() if not v][:500]:
            _hits.pop(k, None)


@router.post("/embed")
def embed(body: PlaygroundEmbedIn, request: Request):
    _limit(request)
    out = []
    for data in body.images:
        try:
            rgb = fe.decode_image(data)
        except fe.FaceError as exc:
            raise HTTPException(400, str(exc))
        faces = fe.analyze(rgb, embed=True, max_faces=3)
        if not faces:
            out.append({"ok": False, "reason": "no_face", "message": "No face found. Look straight at the camera."})
        elif len(faces) > 1:
            out.append({"ok": False, "reason": "multiple_faces", "message": "Only one person should be in view."})
        elif not faces[0].usable:
            out.append({"ok": False, "reason": faces[0].problems[0], "message": "Image quality is too low: " + ", ".join(faces[0].problems),
                        "face": faces[0].public()})
        else:
            f = faces[0]
            out.append({"ok": True, "embedding": [round(float(x), 5) for x in f.embedding], "face": f.public()})
    return {"results": out}


@router.post("/verify")
def verify(body: PlaygroundVerifyIn, request: Request):
    _limit(request)
    if any(len(e) != 128 for e in body.enrolled):
        raise HTTPException(400, "Each enrolled embedding must have 128 numbers.")
    gallery = np.asarray(body.enrolled, dtype=np.float32)
    try:
        rgb = fe.decode_image(body.image)
    except fe.FaceError as exc:
        raise HTTPException(400, str(exc))
    faces = fe.analyze(rgb, embed=True, max_faces=6)
    out = []
    for f in faces:
        item = f.public()
        if not f.usable:
            item["decision"] = "low_quality"
        else:
            d = float(fe.distances(f.embedding, gallery).min())
            item.update(distance=round(d, 3), decision="match" if d <= body.threshold else "no_match",
                        confidence=round(max(0.0, min(1.0, 1 - d / 0.8)), 3))
        out.append(item)
    h, w = rgb.shape[:2]
    return {"faces": out, "image": {"width": w, "height": h}}
