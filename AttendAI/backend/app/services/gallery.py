"""In-memory cache of a class's face templates, so a live video feed does not decrypt
and load every embedding on each frame. Entries expire after a few seconds, which also
keeps several serverless instances in step with each other."""
import threading
import time

import numpy as np
from sqlalchemy.orm import Session

from .. import config
from ..models import FaceTemplate, Student, utcnow
from ..security import decrypt_vector

_TTL = 15.0
_cache: dict[int, tuple[float, np.ndarray, list[int]]] = {}
_lock = threading.Lock()
_last_purge = 0.0


def invalidate(class_id: int | None = None):
    with _lock:
        if class_id is None:
            _cache.clear()
        else:
            _cache.pop(class_id, None)


def load(db: Session, class_id: int) -> tuple[np.ndarray, list[int]]:
    now = time.time()
    with _lock:
        hit = _cache.get(class_id)
        if hit and hit[0] > now:
            return hit[1], hit[2]
    rows = (db.query(FaceTemplate.student_id, FaceTemplate.embedding_enc)
            .join(Student, Student.id == FaceTemplate.student_id).filter(Student.class_id == class_id).all())
    vecs, owners = [], []
    for sid, enc in rows:
        v = decrypt_vector(enc)
        if v is not None and v.shape == (128,):
            vecs.append(v)
            owners.append(int(sid))
    mat = np.vstack(vecs).astype(np.float32) if vecs else np.zeros((0, 128), dtype=np.float32)
    with _lock:
        _cache[class_id] = (now + _TTL, mat, owners)
    return mat, owners


def purge_demo_templates(db: Session) -> int:
    """Demo mode only: delete templates older than the TTL (checked at most every 2 minutes)."""
    global _last_purge
    if not config.DEMO_MODE or time.time() - _last_purge < 120:
        return 0
    _last_purge = time.time()
    from datetime import timedelta
    cutoff = utcnow() - timedelta(minutes=config.DEMO_TEMPLATE_TTL_MINUTES)
    n = db.query(FaceTemplate).filter(FaceTemplate.created_at < cutoff).delete(synchronize_session=False)
    db.commit()
    if n:
        invalidate()
    return n
