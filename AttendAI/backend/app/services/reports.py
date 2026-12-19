"""Read-only analytics: dashboard numbers, class matrix, CSV, and threshold calibration."""
import csv
import io
import itertools
import random
from collections import defaultdict

import numpy as np
from sqlalchemy.orm import Session

from ..models import Attendance, AttendanceSession, ClassRoom, FaceTemplate, Student, User
from ..security import decrypt_vector
from .attendance import iso

LOW_ATTENDANCE = 75.0


def visible_class_ids(db: Session, user: User) -> list[int]:
    q = db.query(ClassRoom.id)
    if user.role != "admin":
        q = q.filter(ClassRoom.teacher_id == user.id)
    return [i for (i,) in q.all()]


def _rate(present: int, late: int, absent: int):
    counted = present + late + absent
    return round(100 * (present + late) / counted, 1) if counted else None


def class_matrix(db: Session, class_id: int, limit_sessions: int = 20) -> dict:
    cls = db.get(ClassRoom, class_id)
    sessions = (db.query(AttendanceSession).filter_by(class_id=class_id, status="closed")
                .order_by(AttendanceSession.started_at.desc()).limit(limit_sessions).all())[::-1]
    students = db.query(Student).filter_by(class_id=class_id).order_by(Student.roll_no).all()
    sids = [s.id for s in sessions]
    recs = db.query(Attendance).filter(Attendance.session_id.in_(sids)).all() if sids else []
    by = {(r.student_id, r.session_id): r for r in recs}
    rows = []
    for st in students:
        cells, p, l, a, e = [], 0, 0, 0, 0
        for se in sessions:
            r = by.get((st.id, se.id))
            s = r.status if r else "absent"
            cells.append(s)
            p, l, a, e = p + (s == "present"), l + (s == "late"), a + (s == "absent"), e + (s == "excused")
        rate = _rate(p, l, a)
        rows.append({"student_id": st.id, "roll_no": st.roll_no, "name": st.name, "cells": cells,
                     "present": p, "late": l, "absent": a, "excused": e, "rate": rate,
                     "at_risk": rate is not None and rate < LOW_ATTENDANCE})
    trend = []
    for se in sessions:
        got = sum(1 for st in students if by.get((st.id, se.id)) and by[(st.id, se.id)].status in ("present", "late"))
        trend.append({"session_id": se.id, "title": se.title, "date": iso(se.started_at),
                      "rate": round(100 * got / len(students), 1) if students else 0.0})
    return {"class": {"id": cls.id, "code": cls.code, "name": cls.name}, "sessions": [
        {"id": s.id, "title": s.title, "date": iso(s.started_at)} for s in sessions], "rows": rows, "trend": trend,
        "low_threshold": LOW_ATTENDANCE}


def overview(db: Session, user: User) -> dict:
    ids = visible_class_ids(db, user)
    classes = db.query(ClassRoom).filter(ClassRoom.id.in_(ids)).all() if ids else []
    students = db.query(Student).filter(Student.class_id.in_(ids)).all() if ids else []
    enrolled = set()
    if students:
        enrolled = {sid for (sid,) in db.query(FaceTemplate.student_id).filter(
            FaceTemplate.student_id.in_([s.id for s in students])).distinct().all()}
    sessions = (db.query(AttendanceSession).filter(AttendanceSession.class_id.in_(ids))
                .order_by(AttendanceSession.started_at.desc()).limit(40).all()) if ids else []
    names = {c.id: c.name for c in classes}
    trend, recent = [], []
    for se in sessions:
        total = sum(1 for s in students if s.class_id == se.class_id)
        got = db.query(Attendance).filter(Attendance.session_id == se.id, Attendance.status.in_(("present", "late"))).count()
        rate = round(100 * got / total, 1) if total else 0.0
        if se.status == "closed":
            trend.append({"date": iso(se.started_at), "title": se.title, "rate": rate})
        if len(recent) < 6:
            recent.append({"id": se.id, "title": se.title, "class": names.get(se.class_id), "status": se.status,
                           "mode": se.mode, "date": iso(se.started_at), "rate": rate, "present": got, "total": total})
    trend = trend[:14][::-1]
    at_risk = []
    for c in classes:
        for r in class_matrix(db, c.id, 12)["rows"]:
            if r["at_risk"]:
                at_risk.append({"student_id": r["student_id"], "name": r["name"], "roll_no": r["roll_no"],
                                "class": c.name, "rate": r["rate"]})
    at_risk.sort(key=lambda r: r["rate"])
    avg = round(sum(t["rate"] for t in trend) / len(trend), 1) if trend else None
    return {"kpis": {"classes": len(classes), "students": len(students), "enrolled_faces": len(enrolled),
                     "sessions": len(sessions), "avg_rate": avg,
                     "enrolment_coverage": round(100 * len(enrolled) / len(students), 1) if students else 0.0},
            "trend": trend, "recent": recent, "at_risk": at_risk[:8]}


def class_csv(db: Session, class_id: int) -> str:
    m = class_matrix(db, class_id, 60)
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["Roll no", "Name"] + [f"{(s['date'] or '')[:10]} {s['title']}" for s in m["sessions"]] +
               ["Present", "Late", "Absent", "Excused", "Attendance %"])
    for r in m["rows"]:
        w.writerow([r["roll_no"], r["name"]] + r["cells"] + [r["present"], r["late"], r["absent"], r["excused"],
                                                              "" if r["rate"] is None else r["rate"]])
    return buf.getvalue()


def calibration(db: Session, class_ids: list[int], max_pairs: int = 6000, seed: int = 7) -> dict:
    """Pair-level genuine vs impostor distances from REAL enrolled templates (demo/seed students have none)."""
    rows = (db.query(FaceTemplate.student_id, FaceTemplate.embedding_enc).join(Student, Student.id == FaceTemplate.student_id)
            .filter(Student.class_id.in_(class_ids)).all()) if class_ids else []
    per: dict[int, list] = defaultdict(list)
    for sid, enc in rows:
        v = decrypt_vector(enc)
        if v is not None and v.shape == (128,):
            per[sid].append(v)
    genuine, impostor = [], []
    for vs in per.values():
        for a, b in itertools.combinations(vs, 2):
            genuine.append(float(np.linalg.norm(a - b)))
    rng = random.Random(seed)
    ids = list(per)
    for i, j in itertools.combinations(ids, 2):
        pairs = [(a, b) for a in per[i] for b in per[j]]
        rng.shuffle(pairs)
        for a, b in pairs[:max(1, max_pairs // max(1, len(ids) * (len(ids) - 1) // 2))]:
            impostor.append(float(np.linalg.norm(a - b)))
    out = {"students_with_templates": len(ids), "templates": sum(len(v) for v in per.values()),
           "genuine_pairs": len(genuine), "impostor_pairs": len(impostor), "ready": bool(genuine and impostor)}
    edges = [round(x * 0.05, 2) for x in range(0, 25)]
    def hist(vals):
        h, _ = np.histogram(vals, bins=edges) if vals else (np.zeros(len(edges) - 1, dtype=int), None)
        return [int(x) for x in h]
    out["bins"] = edges[:-1]
    out["genuine_hist"], out["impostor_hist"] = hist(genuine), hist(impostor)
    if out["ready"]:
        g, im = np.array(genuine), np.array(impostor)
        sweep = []
        for t in np.arange(0.30, 0.801, 0.02):
            sweep.append({"t": round(float(t), 2), "far": round(float((im <= t).mean()), 4),
                          "frr": round(float((g > t).mean()), 4)})
        best = min(sweep, key=lambda s: abs(s["far"] - s["frr"]))
        zero_far = [s for s in sweep if s["far"] == 0.0]
        out["sweep"] = sweep
        out["suggested_threshold"] = best["t"]
        out["safe_threshold"] = max((s["t"] for s in zero_far), default=None)
        out["genuine_mean"], out["impostor_mean"] = round(float(g.mean()), 3), round(float(im.mean()), 3)
    return out
