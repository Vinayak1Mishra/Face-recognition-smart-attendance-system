"""Attendance sessions: live recognition, secure (liveness) check-in, manual edits, closing."""
import secrets
import time

import jwt
from fastapi import APIRouter, Depends, HTTPException, Response
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from .. import config
from ..database import get_db
from ..models import Attendance, AttendanceSession, AuditLog, ClassRoom, Student, User, utcnow
from ..schemas import FrameIn, ManualIn, SessionIn, VerifyIn
from ..security import current_user, make_token, read_token
from ..services import attendance as att
from ..services import face_engine as fe
from ..services import gallery, report
from .classes import audit, own_class

router = APIRouter(tags=["sessions"])


def own_session(db: Session, user: User, sid: int) -> AttendanceSession:
    s = db.get(AttendanceSession, sid)
    if not s:
        raise HTTPException(404, "Session not found.")
    own_class(db, user, s.class_id)
    return s


def session_out(db: Session, s: AttendanceSession) -> dict:
    cls = s.classroom
    return {"id": s.id, "class_id": s.class_id, "class_name": cls.name, "class_code": cls.code, "title": s.title,
            "mode": s.mode, "status": s.status, "capture_photos": s.capture_photos, "started_at": att.iso(s.started_at), "ended_at": att.iso(s.ended_at),
            "late_after_min": s.late_after_min, "notify": s.notify, "counts": att.counts(db, s)}


def roster(db: Session, s: AttendanceSession) -> list[dict]:
    recs = {r.student_id: r for r in db.query(Attendance).filter_by(session_id=s.id).all()}
    out = []
    for st in db.query(Student).filter_by(class_id=s.class_id).order_by(Student.roll_no).all():
        r = recs.get(st.id)
        out.append({"student_id": st.id, "roll_no": st.roll_no, "name": st.name,
                    "status": r.status if r else ("absent" if s.status == "closed" else "waiting"),
                    "method": r.method if r else None, "marked_at": att.iso(r.marked_at) if r else None,
                    "distance": round(r.distance, 3) if r and r.distance is not None else None,
                    "liveness": bool(r.liveness) if r else False})
    return out


@router.get("/sessions")
def list_sessions(class_id: int | None = None, status: str | None = None, db: Session = Depends(get_db),
                  user: User = Depends(current_user)):
    q = db.query(AttendanceSession).join(ClassRoom)
    if user.role != "admin":
        q = q.filter(ClassRoom.teacher_id == user.id)
    if class_id:
        q = q.filter(AttendanceSession.class_id == class_id)
    if status:
        q = q.filter(AttendanceSession.status == status)
    return [session_out(db, s) for s in q.order_by(AttendanceSession.started_at.desc()).limit(60).all()]


@router.post("/sessions", status_code=201)
def start_session(body: SessionIn, db: Session = Depends(get_db), user: User = Depends(current_user)):
    own_class(db, user, body.class_id)
    s = AttendanceSession(class_id=body.class_id, title=body.title.strip(), mode=body.mode,
                          late_after_min=body.late_after_min, notify=body.notify, capture_photos=body.capture_photos,
                          created_by=user.id)
    db.add(s)
    db.commit()
    audit(db, user, "session.start", f"{s.title} ({s.mode})")
    return session_out(db, s)


@router.get("/sessions/{sid}")
def get_session(sid: int, db: Session = Depends(get_db), user: User = Depends(current_user)):
    report.purge_snapshots(db)
    s = own_session(db, user, sid)
    return {**session_out(db, s), "roster": roster(db, s)}


@router.get("/sessions/{sid}/report.xlsx")
def report_xlsx(sid: int, db: Session = Depends(get_db), user: User = Depends(current_user)):
    """Excel attendance sheet, with face photos embedded when the session captured them."""
    report.purge_snapshots(db)
    s = own_session(db, user, sid)
    data = report.build_xlsx(s, report.collect(db, s))
    safe = "".join(c if c.isalnum() else "-" for c in s.classroom.code)
    return Response(data, media_type=report.XLSX_MIME,
                    headers={"Content-Disposition": f'attachment; filename="attendance-{safe}-{s.id}.xlsx"'})


@router.post("/sessions/{sid}/report/email")
def report_email(sid: int, db: Session = Depends(get_db), user: User = Depends(current_user)):
    """Email the report (list + Excel + inline face photos) to the signed-in teacher, or REPORT_TO if set."""
    report.purge_snapshots(db)
    s = own_session(db, user, sid)
    to = report.report_recipient(user)
    row = report.send_report(db, s, to, user.name, kind="report")
    audit(db, user, "report.email", f"{s.title} -> {to}: {row.status}")
    return {"to": to, "status": row.status, "provider": row.provider, "error": row.error}


@router.delete("/sessions/{sid}", status_code=204)
def delete_session(sid: int, db: Session = Depends(get_db), user: User = Depends(current_user)):
    s = own_session(db, user, sid)
    db.delete(s)
    db.commit()
    audit(db, user, "session.delete", s.title)


@router.post("/sessions/{sid}/close")
def close(sid: int, db: Session = Depends(get_db), user: User = Depends(current_user)):
    s = own_session(db, user, sid)
    teacher = db.get(User, s.created_by) if s.created_by else user
    c = att.close_session(db, s, teacher)
    audit(db, user, "session.close", f"{s.title}: {c['marked']}/{c['total']}")
    return {**session_out(db, s), "roster": roster(db, s)}


@router.patch("/sessions/{sid}/attendance/{student_id}")
def manual(sid: int, student_id: int, body: ManualIn, db: Session = Depends(get_db), user: User = Depends(current_user)):
    s = own_session(db, user, sid)
    st = db.get(Student, student_id)
    if not st or st.class_id != s.class_id:
        raise HTTPException(404, "Student is not in this class.")
    rec = db.query(Attendance).filter_by(session_id=sid, student_id=student_id).first()
    if rec:
        rec.status, rec.method, rec.distance, rec.liveness = body.status, "manual", None, False
    else:
        db.add(Attendance(session_id=sid, student_id=student_id, status=body.status, method="manual", marked_at=utcnow()))
    db.commit()
    audit(db, user, "attendance.manual", f"{st.roll_no} -> {body.status} in {s.title}")
    return {"ok": True, "counts": att.counts(db, s)}


# ------------------------------------------------------------------ recognition
def _threshold(db: Session, s: AttendanceSession) -> float:
    return db.get(ClassRoom, s.class_id).threshold or config.MATCH_THRESHOLD


def _open(s: AttendanceSession):
    if s.status != "open":
        raise HTTPException(409, "This session is closed.")


def _mark_and_notify(db, s, st, m, *, liveness: bool, rgb=None, face=None):
    snap = fe.make_thumb(rgb, face.box) if (s.capture_photos and rgb is not None and face is not None) else None
    try:
        rec, created = att.mark(db, s, st, method="face", distance=m.distance, liveness=liveness, snapshot=snap)
    except IntegrityError:               # two frames raced to mark the same student
        db.rollback()
        rec, created = db.query(Attendance).filter_by(session_id=s.id, student_id=st.id).one(), False
    if created:
        att.notify_present(db, s, st, rec)
    return rec, created


@router.post("/sessions/{sid}/recognize")
def recognize(sid: int, body: FrameIn, db: Session = Depends(get_db), user: User = Depends(current_user)):
    """One video frame in, every face in it identified. In classroom mode a recognised student is marked."""
    s = own_session(db, user, sid)
    _open(s)
    gallery.purge_demo_templates(db)
    t0 = time.perf_counter()
    try:
        rgb = fe.decode_image(body.image)
    except fe.FaceError as exc:
        raise HTTPException(400, str(exc))
    faces = fe.analyze(rgb, embed=True, max_faces=8)
    mat, owners = gallery.load(db, s.class_id)
    thr = _threshold(db, s)
    out = []
    for f in faces:
        item = f.public()
        if not f.usable:
            item.update(decision="low_quality")
            out.append(item)
            continue
        m = fe.match_one(f.embedding, mat, owners, thr, config.MATCH_MARGIN)
        item.update(decision=m.decision, distance=round(m.distance, 3), confidence=round(m.confidence, 3))
        if m.decision == "matched":
            st = db.get(Student, m.student_id)
            item["student"] = {"id": st.id, "name": st.name, "roll_no": st.roll_no}
            if s.mode == "classroom":
                rec, created = _mark_and_notify(db, s, st, m, liveness=False, rgb=rgb, face=f)
                item.update(marked=created, status=rec.status)
            else:
                item["note"] = "Secure mode: complete the head-turn check to be marked."
        out.append(item)
    h, w = rgb.shape[:2]
    return {"faces": out, "image": {"width": w, "height": h}, "enrolled_templates": len(owners),
            "threshold": thr, "latency_ms": round((time.perf_counter() - t0) * 1000), "counts": att.counts(db, s)}


# ------------------------------------------------------------------ secure mode (active liveness)
@router.post("/sessions/{sid}/secure/challenge")
def challenge(sid: int, db: Session = Depends(get_db), user: User = Depends(current_user)):
    s = own_session(db, user, sid)
    _open(s)
    steps = ["left", "right"] if secrets.randbelow(2) else ["right", "left"]
    token = make_token({"kind": "liveness", "sid": sid, "steps": steps, "nonce": secrets.token_hex(6)}, minutes=2)
    return {"token": token, "steps": steps, "expires_in": 120,
            "prompt": f"Look at the camera, then slowly turn your head to your {steps[0]}, then to your {steps[1]}."}


@router.post("/sessions/{sid}/secure/verify")
def verify(sid: int, body: VerifyIn, db: Session = Depends(get_db), user: User = Depends(current_user)):
    s = own_session(db, user, sid)
    _open(s)
    try:
        claims = read_token(body.token)
        if claims.get("kind") != "liveness" or claims.get("sid") != sid:
            raise jwt.InvalidTokenError("wrong challenge")
        steps = claims["steps"]
    except (jwt.PyJWTError, KeyError):
        raise HTTPException(400, "The challenge expired. Start again.")
    faces: list[fe.Face] = []
    rgbs = []
    for i, data in enumerate(body.frames):
        try:
            rgb = fe.decode_image(data)
        except fe.FaceError as exc:
            raise HTTPException(400, f"Frame {i + 1}: {exc}")
        found = fe.analyze(rgb, embed=True, max_faces=3)
        if len(found) != 1:
            return {"passed": False, "matched": False,
                    "reason": "Exactly one face must be in view for the whole check." if found else "Face lost during the check."}
        faces.append(found[0])
        rgbs.append(rgb)
    live = fe.check_liveness(faces, steps)
    if not live["passed"]:
        return {"passed": False, "matched": False, "reason": live["reason"], "liveness": live}
    usable = [f for f in faces if f.usable] or faces
    probe = min(usable, key=lambda f: abs(f.yaw))
    probe_rgb = rgbs[faces.index(probe)]
    mat, owners = gallery.load(db, s.class_id)
    m = fe.match_one(probe.embedding, mat, owners, _threshold(db, s), config.MATCH_MARGIN)
    res = {"passed": True, "matched": m.decision == "matched", "decision": m.decision,
           "distance": round(m.distance, 3), "liveness": live}
    if m.decision == "matched":
        st = db.get(Student, m.student_id)
        rec, created = _mark_and_notify(db, s, st, m, liveness=True, rgb=probe_rgb, face=probe)
        res.update(student={"id": st.id, "name": st.name, "roll_no": st.roll_no}, status=rec.status, marked=created,
                   reason="Live person confirmed and recognised.")
    else:
        res["reason"] = "Live person, but no confident match." if m.decision == "unknown" else "Too close to two students to be sure."
    return res
