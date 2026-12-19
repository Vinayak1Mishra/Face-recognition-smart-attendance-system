"""Public, stateless playground. Nothing is stored: not the photos, not the embeddings.
The browser keeps the enrolled embeddings in memory and sends them back for each check."""
import base64
import re
import time
from collections import defaultdict, deque
from types import SimpleNamespace
from typing import Optional

import numpy as np
from fastapi import APIRouter, HTTPException, Request, Response
from pydantic import BaseModel, Field

from ..schemas import PlaygroundEmbedIn, PlaygroundVerifyIn
from ..services import face_engine as fe
from ..services import report as reportsvc
from ..models import utcnow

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


# ------------------------------------------------------------------ visitor demo: several people, still stateless
class Person(BaseModel):
    name: str = Field(min_length=1, max_length=40)
    embeddings: list[list[float]] = Field(min_length=1, max_length=8)


class IdentifyIn(BaseModel):
    people: list[Person] = Field(min_length=1, max_length=8)
    image: str = Field(min_length=20)
    threshold: float = Field(default=0.5, ge=0.2, le=0.9)


@router.post("/identify")
def identify(body: IdentifyIn, request: Request):
    """Who is in this frame? People and their embeddings come from the browser; nothing is stored."""
    _limit(request)
    vecs, owners = [], []
    for i, p in enumerate(body.people):
        for e in p.embeddings:
            if len(e) != 128:
                raise HTTPException(400, "Each embedding must have 128 numbers.")
            vecs.append(e)
            owners.append(i)
    gallery = np.asarray(vecs, dtype=np.float32)
    try:
        rgb = fe.decode_image(body.image)
    except fe.FaceError as exc:
        raise HTTPException(400, str(exc))
    out = []
    for f in fe.analyze(rgb, embed=True, max_faces=6):
        item = f.public()
        if not f.usable:
            item["decision"] = "low_quality"
        else:
            m = fe.match_one(f.embedding, gallery, owners, body.threshold, 0.04)
            item.update(decision=m.decision, distance=round(m.distance, 3))
            if m.decision == "matched":
                item["person"] = body.people[m.student_id].name
                item["person_index"] = m.student_id
                item["thumb"] = "data:image/jpeg;base64," + base64.b64encode(fe.make_thumb(rgb, f.box)).decode()
        out.append(item)
    return {"faces": out}


class ReportRow(BaseModel):
    name: str = Field(max_length=60)
    status: str = Field(pattern="^(present|absent)$")
    time: str = Field(default="", max_length=20)
    photo: Optional[str] = Field(default=None, max_length=60000)


class ReportIn(BaseModel):
    title: str = Field(default="Demo session", max_length=80)
    rows: list[ReportRow] = Field(min_length=1, max_length=30)


@router.post("/report")
def demo_report(body: ReportIn, request: Request):
    """Build the Excel report (with photos) from data the browser sends. Nothing is kept."""
    _limit(request)
    rows = []
    for i, r in enumerate(body.rows, 1):
        photo = None
        if r.photo:
            try:
                photo = base64.b64decode(re.sub(r"^data:image/\w+;base64,", "", r.photo), validate=False)
            except Exception:  # noqa: BLE001
                photo = None
        rows.append({"roll_no": str(i), "name": r.name, "email": "", "status": r.status, "time": r.time, "method": "face" if r.status == "present" else "",
                     "distance": None, "live": False, "photo": photo})
    sess = SimpleNamespace(title=body.title, started_at=utcnow(), mode="demo", capture_photos=True,
                           classroom=SimpleNamespace(name="Visitor demo", code="DEMO"))
    data = reportsvc.build_xlsx(sess, rows)
    return Response(data, media_type=reportsvc.XLSX_MIME,
                    headers={"Content-Disposition": 'attachment; filename="attendance-demo.xlsx"'})
