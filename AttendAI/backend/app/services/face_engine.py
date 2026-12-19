"""Face engine: detect -> align (5-point landmarks) -> embed (128-d) -> match.

Models (both ship inside the repo, no download at run time):
  * dlib frontal face detector  (HOG + linear SVM, built into dlib, no weight file)
  * shape_predictor_5_face_landmarks.dat   (alignment, 9 MB)
  * dlib_face_recognition_resnet_model_v1.dat (ResNet embedding, 22 MB, 128-d)

Only the 128 numbers ("embedding") are ever stored. Photos are decoded in memory
and dropped as soon as the request finishes.
"""
from __future__ import annotations

import base64
import hashlib
import re
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional, Sequence

import cv2
import dlib
import numpy as np

MODEL_DIR = Path(__file__).resolve().parents[1] / "ml" / "models"
LANDMARK_MODEL = MODEL_DIR / "shape_predictor_5_face_landmarks.dat"
EMBED_MODEL = MODEL_DIR / "dlib_face_recognition_resnet_model_v1.dat"

MAX_IMAGE_SIDE = 640          # frames are shrunk to this before detection
MIN_FACE_PX = 70              # smaller faces are too far away to match reliably
MIN_SHARPNESS = 25.0          # variance of Laplacian on a 112x112 face crop
BRIGHTNESS_RANGE = (35, 225)  # mean grey level of the face crop
DEFAULT_THRESHOLD = 0.50      # euclidean distance; dlib's own default is 0.60
DEFAULT_MARGIN = 0.04         # best must beat the runner-up (another person) by this


class FaceError(ValueError):
    """The uploaded image could not be used (bad data, not an image, too large)."""


@dataclass
class Face:
    box: tuple[float, float, float, float]          # x, y, w, h as fractions of the image
    px: int                                          # face width in pixels (after resize)
    landmarks: list[tuple[float, float]]             # 5 points, pixels
    yaw: float                                       # head turn proxy (see _yaw)
    roll_deg: float
    sharpness: float
    brightness: float
    score: float                                     # detector confidence
    embedding: Optional[np.ndarray] = None
    problems: list[str] = field(default_factory=list)

    @property
    def usable(self) -> bool:
        return not self.problems

    def public(self) -> dict:
        x, y, w, h = self.box
        return {
            "box": [round(x, 4), round(y, 4), round(w, 4), round(h, 4)],
            "px": self.px,
            "yaw": round(self.yaw, 3),
            "sharpness": round(self.sharpness, 1),
            "brightness": round(self.brightness, 1),
            "quality_ok": self.usable,
            "problems": self.problems,
        }


class _Stats:
    """Tiny rolling latency tracker so the ML Lab page can show real numbers."""

    def __init__(self, keep: int = 200):
        self.keep = keep
        self.detect: list[float] = []
        self.embed: list[float] = []
        self.calls = 0
        self.lock = threading.Lock()

    def add(self, detect_ms: float, embed_ms: float):
        with self.lock:
            self.calls += 1
            self.detect = (self.detect + [detect_ms])[-self.keep:]
            if embed_ms:
                self.embed = (self.embed + [embed_ms])[-self.keep:]

    def snapshot(self) -> dict:
        with self.lock:
            def avg(v): return round(sum(v) / len(v), 1) if v else None
            def p95(v): return round(float(np.percentile(v, 95)), 1) if v else None
            return {"frames_processed": self.calls, "avg_detect_ms": avg(self.detect),
                    "p95_detect_ms": p95(self.detect), "avg_embed_ms": avg(self.embed),
                    "p95_embed_ms": p95(self.embed)}


stats = _Stats()
_lock = threading.Lock()
_models: dict = {}


def _load():
    """Lazy, thread-safe model load (keeps cold starts fast for /health)."""
    if _models:
        return _models
    with _lock:
        if not _models:
            _models["detector"] = dlib.get_frontal_face_detector()
            _models["shape"] = dlib.shape_predictor(str(LANDMARK_MODEL))
            _models["embed"] = dlib.face_recognition_model_v1(str(EMBED_MODEL))
    return _models


def model_info() -> dict:
    def digest(p: Path) -> str:
        h = hashlib.sha256()
        with open(p, "rb") as f:
            for chunk in iter(lambda: f.read(1 << 20), b""):
                h.update(chunk)
        return h.hexdigest()[:12]
    return {
        "detector": {"name": "dlib frontal face detector", "type": "HOG features + linear SVM"},
        "landmarks": {"name": "dlib 5-point shape predictor", "file": LANDMARK_MODEL.name,
                      "size_mb": round(LANDMARK_MODEL.stat().st_size / 1e6, 1), "sha256": digest(LANDMARK_MODEL)},
        "embedder": {"name": "dlib face recognition ResNet", "file": EMBED_MODEL.name, "dimensions": 128,
                     "size_mb": round(EMBED_MODEL.stat().st_size / 1e6, 1), "sha256": digest(EMBED_MODEL),
                     "alignment": "similarity transform from 5 landmarks, 150x150 chip, 25% padding"},
        "matching": {"metric": "euclidean distance between embeddings", "default_threshold": DEFAULT_THRESHOLD,
                     "margin": DEFAULT_MARGIN},
        "quality_gates": {"min_face_px": MIN_FACE_PX, "min_sharpness": MIN_SHARPNESS,
                          "brightness_range": list(BRIGHTNESS_RANGE)},
    }


# ----------------------------------------------------------------- decoding
_DATA_URL = re.compile(r"^data:image/[a-zA-Z0-9.+-]+;base64,")


def decode_image(data: str, max_side: int = MAX_IMAGE_SIDE) -> np.ndarray:
    """data URL or plain base64 -> RGB uint8 array, longest side <= max_side."""
    if not isinstance(data, str) or not data:
        raise FaceError("No image received.")
    if len(data) > 8_000_000:
        raise FaceError("Image is too large.")
    payload = _DATA_URL.sub("", data, count=1)
    try:
        raw = base64.b64decode(payload, validate=False)
    except Exception as exc:  # noqa: BLE001
        raise FaceError("Image is not valid base64.") from exc
    arr = np.frombuffer(raw, dtype=np.uint8)
    bgr = cv2.imdecode(arr, cv2.IMREAD_COLOR)
    if bgr is None:
        raise FaceError("That file is not a readable image.")
    h, w = bgr.shape[:2]
    scale = max_side / max(h, w)
    if scale < 1:
        bgr = cv2.resize(bgr, (int(w * scale), int(h * scale)), interpolation=cv2.INTER_AREA)
    return np.ascontiguousarray(cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB))


def make_thumb(rgb: np.ndarray, box, size: int = 120, quality: int = 80) -> bytes:
    """Small square JPEG of a face (box = x, y, w, h fractions) with some margin. Used only for the optional report."""
    h, w = rgb.shape[:2]
    x, y, bw, bh = box
    cx, cy, side = (x + bw / 2) * w, (y + bh / 2) * h, max(bw * w, bh * h) * 1.5
    x0, y0 = int(max(0, cx - side / 2)), int(max(0, cy - side / 2))
    x1, y1 = int(min(w, cx + side / 2)), int(min(h, cy + side / 2))
    crop = rgb[y0:y1, x0:x1]
    if crop.size == 0:
        crop = rgb
    crop = cv2.resize(crop, (size, size), interpolation=cv2.INTER_AREA)
    ok, buf = cv2.imencode(".jpg", cv2.cvtColor(crop, cv2.COLOR_RGB2BGR), [cv2.IMWRITE_JPEG_QUALITY, quality])
    return buf.tobytes() if ok else b""


def encode_jpeg_b64(rgb: np.ndarray, quality: int = 85) -> str:
    ok, buf = cv2.imencode(".jpg", cv2.cvtColor(rgb, cv2.COLOR_RGB2BGR), [cv2.IMWRITE_JPEG_QUALITY, quality])
    return "data:image/jpeg;base64," + base64.b64encode(buf.tobytes()).decode()


# ----------------------------------------------------------------- analysis
def _yaw(pts: list[tuple[float, float]]) -> tuple[float, float]:
    """Head-turn proxy from the 5-point model.

    Points 0,1 = one eye (outer, inner), 2,3 = the other eye (inner, outer), 4 = base of nose.
    yaw  = horizontal offset of the nose from the eye midpoint, divided by eye span.
           ~0 when facing the camera. Positive = the person turned to THEIR left
           (their left appears on the right of an un-mirrored camera image).
    roll = angle of the line between the two eye centres, in degrees.
    """
    p = np.array(pts, dtype=np.float32)
    eye_a = (p[0] + p[1]) / 2
    eye_b = (p[2] + p[3]) / 2
    mid = (eye_a + eye_b) / 2
    span = float(np.linalg.norm(eye_a - eye_b)) or 1.0
    # dlib lists the subject's right eye first, which sits on the image's left side
    left_img, right_img = (eye_a, eye_b) if eye_a[0] < eye_b[0] else (eye_b, eye_a)
    yaw = float((p[4][0] - mid[0]) / span)
    roll = float(np.degrees(np.arctan2(right_img[1] - left_img[1], right_img[0] - left_img[0])))
    return yaw, roll


def analyze(rgb: np.ndarray, embed: bool = True, max_faces: int = 8, upsample: int = 0,
            jitters: int = 0) -> list[Face]:
    """Find faces, check quality, and (optionally) compute the 128-d embedding for each."""
    m = _load()
    h, w = rgb.shape[:2]
    t0 = time.perf_counter()
    rects, scores, _ = m["detector"].run(rgb, upsample, 0.0)
    detect_ms = (time.perf_counter() - t0) * 1000
    order = sorted(range(len(rects)), key=lambda i: -(rects[i].width() * rects[i].height()))[:max_faces]
    faces: list[Face] = []
    gray = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY)
    t1 = time.perf_counter()
    for i in order:
        r = rects[i]
        shape = m["shape"](rgb, r)
        pts = [(float(shape.part(k).x), float(shape.part(k).y)) for k in range(5)]
        yaw, roll = _yaw(pts)
        x0, y0 = max(r.left(), 0), max(r.top(), 0)
        x1, y1 = min(r.right(), w), min(r.bottom(), h)
        crop = gray[y0:y1, x0:x1]
        if crop.size == 0:
            continue
        crop = cv2.resize(crop, (112, 112), interpolation=cv2.INTER_AREA)
        sharp = float(cv2.Laplacian(crop, cv2.CV_64F).var())
        bright = float(crop.mean())
        problems = []
        if r.width() < MIN_FACE_PX:
            problems.append("too_far")
        if sharp < MIN_SHARPNESS:
            problems.append("blurry")
        if not (BRIGHTNESS_RANGE[0] <= bright <= BRIGHTNESS_RANGE[1]):
            problems.append("too_dark" if bright < BRIGHTNESS_RANGE[0] else "too_bright")
        if abs(roll) > 30:
            problems.append("tilted")
        face = Face(box=(x0 / w, y0 / h, (x1 - x0) / w, (y1 - y0) / h), px=int(r.width()), landmarks=pts,
                    yaw=yaw, roll_deg=roll, sharpness=sharp, brightness=bright,
                    score=float(scores[i]), problems=problems)
        if embed:
            vec = m["embed"].compute_face_descriptor(rgb, shape, jitters)
            face.embedding = np.asarray(vec, dtype=np.float32)
        faces.append(face)
    stats.add(detect_ms, ((time.perf_counter() - t1) * 1000) if embed and faces else 0)
    return faces


# ----------------------------------------------------------------- matching
def distances(query: np.ndarray, gallery: np.ndarray) -> np.ndarray:
    return np.linalg.norm(gallery - query[None, :], axis=1)


@dataclass
class Match:
    student_id: Optional[int]
    distance: float
    runner_up: Optional[float]
    decision: str            # matched | unknown | ambiguous

    @property
    def confidence(self) -> float:
        """Display-only score in 0..1. Not a probability; 1.0 means distance 0."""
        return float(max(0.0, min(1.0, 1.0 - self.distance / 0.8)))


def match_one(query: np.ndarray, gallery: np.ndarray, owners: Sequence[int],
              threshold: float = DEFAULT_THRESHOLD, margin: float = DEFAULT_MARGIN) -> Match:
    """Compare one face with every stored template.

    A person's score is the mean of their two closest templates (robust to one odd
    enrolment shot). The best person must be under `threshold` AND beat the next
    person by `margin`, otherwise the face is reported as unknown / ambiguous
    instead of being guessed.
    """
    if len(owners) == 0:
        return Match(None, 9.0, None, "unknown")
    d = distances(query, gallery)
    per: dict[int, list[float]] = {}
    for dist, owner in zip(d, owners):
        per.setdefault(int(owner), []).append(float(dist))
    scored = sorted(((float(np.mean(sorted(v)[:2])), sid) for sid, v in per.items()))
    best_d, best_id = scored[0]
    runner = scored[1][0] if len(scored) > 1 else None
    if best_d > threshold:
        return Match(None, best_d, runner, "unknown")
    if runner is not None and (runner - best_d) < margin:
        return Match(None, best_d, runner, "ambiguous")
    return Match(best_id, best_d, runner, "matched")


# ----------------------------------------------------------------- liveness
LIVENESS_YAW = 0.16   # |yaw| the head must pass for a turn to count
LIVENESS_CENTER = 0.10


def check_liveness(frames: Sequence[Face], steps: Sequence[str],
                   same_person_max: float = 0.50) -> dict:
    """Active challenge: the person must turn their head through `steps`, e.g. ["left", "right"].

    Checks, over the ordered frames of one capture:
      1. every frame has exactly one usable face,
      2. all frames are the same person (embedding distance to the first frame),
      3. the yaw series reaches each requested direction, in the requested order,
      4. the head also passes near the centre between turns (a flat photo being
         wobbled does not move the nose relative to the eyes the way a real head does).
    This is a basic active-liveness gate, not certified anti-spoofing.
    """
    out = {"passed": False, "reason": "", "yaw": [], "max_pair_distance": None}
    if len(frames) < 4:
        out["reason"] = "Not enough frames captured."
        return out
    base = frames[0].embedding
    worst = 0.0
    for f in frames:
        out["yaw"].append(round(f.yaw, 3))
        if f.embedding is None:
            out["reason"] = "No face in some frames."
            return out
        worst = max(worst, float(np.linalg.norm(f.embedding - base)))
    out["max_pair_distance"] = round(worst, 3)
    if worst > same_person_max:
        out["reason"] = "Different faces appeared during the check."
        return out
    sign = {"left": 1, "right": -1}
    idx = 0
    reached_after = None
    for step in steps:
        s = sign[step]
        found = None
        for i in range(idx, len(frames)):
            if frames[i].yaw * s >= LIVENESS_YAW:
                found = i
                break
        if found is None:
            out["reason"] = f"Turn to your {step} was not seen."
            return out
        reached_after = found
        idx = found + 1
    if len(steps) > 1:
        first_hit = next(i for i, f in enumerate(frames) if f.yaw * sign[steps[0]] >= LIVENESS_YAW)
        between = [f.yaw for f in frames[first_hit:reached_after + 1]]
        if not any(abs(y) <= LIVENESS_CENTER for y in between):
            out["reason"] = "Head did not pass through the centre between turns."
            return out
    out["passed"] = True
    out["reason"] = "Head-turn challenge passed."
    return out


def mean_embedding(faces: Sequence[Face]) -> np.ndarray:
    return np.mean([f.embedding for f in faces if f.embedding is not None], axis=0)
