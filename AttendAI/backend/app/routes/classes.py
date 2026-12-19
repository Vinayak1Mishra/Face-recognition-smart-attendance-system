"""Classes, students, consent and face enrolment."""
import numpy as np
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from .. import config
from ..database import get_db
from ..models import Attendance, AuditLog, ClassRoom, FaceTemplate, Student, User, utcnow
from ..schemas import ClassIn, ClassPatch, ConsentIn, FrameIn, StudentIn, StudentPatch
from ..security import current_user, decrypt_vector, encrypt_vector
from ..services import face_engine as fe
from ..services import gallery
from ..services.attendance import iso

router = APIRouter(tags=["classes"])


def own_class(db: Session, user: User, class_id: int) -> ClassRoom:
    cls = db.get(ClassRoom, class_id)
    if not cls or (user.role != "admin" and cls.teacher_id != user.id):
        raise HTTPException(404, "Class not found.")
    return cls


def own_student(db: Session, user: User, student_id: int) -> Student:
    st = db.get(Student, student_id)
    if not st:
        raise HTTPException(404, "Student not found.")
    own_class(db, user, st.class_id)
    return st


def student_out(st: Student, n_templates: int) -> dict:
    return {"id": st.id, "class_id": st.class_id, "roll_no": st.roll_no, "name": st.name, "email": st.email,
            "consent_at": iso(st.consent_at), "consent_note": st.consent_note, "templates": n_templates,
            "enrolled": n_templates > 0}


def audit(db: Session, user: User, action: str, detail: str):
    db.add(AuditLog(user_id=user.id, action=action, detail=detail[:300]))
    db.commit()


# ------------------------------------------------------------------ classes
@router.get("/classes")
def list_classes(db: Session = Depends(get_db), user: User = Depends(current_user)):
    q = db.query(ClassRoom).order_by(ClassRoom.name)
    if user.role != "admin":
        q = q.filter(ClassRoom.teacher_id == user.id)
    out = []
    for c in q.all():
        n = db.query(Student).filter_by(class_id=c.id).count()
        enrolled = (db.query(FaceTemplate.student_id).join(Student).filter(Student.class_id == c.id).distinct().count())
        out.append({"id": c.id, "code": c.code, "name": c.name, "students": n, "enrolled": enrolled,
                    "threshold": c.threshold, "effective_threshold": c.threshold or config.MATCH_THRESHOLD})
    return out


@router.post("/classes", status_code=201)
def create_class(body: ClassIn, db: Session = Depends(get_db), user: User = Depends(current_user)):
    c = ClassRoom(code=body.code.strip(), name=body.name.strip(), teacher_id=user.id, threshold=body.threshold)
    db.add(c)
    db.commit()
    audit(db, user, "class.create", c.name)
    return {"id": c.id, "code": c.code, "name": c.name}


@router.patch("/classes/{class_id}")
def patch_class(class_id: int, body: ClassPatch, db: Session = Depends(get_db), user: User = Depends(current_user)):
    c = own_class(db, user, class_id)
    if body.code is not None:
        c.code = body.code.strip() or c.code
    if body.name is not None:
        c.name = body.name.strip() or c.name
    if body.clear_threshold:
        c.threshold = None
    elif body.threshold is not None:
        c.threshold = body.threshold
    db.commit()
    audit(db, user, "class.update", f"{c.name} threshold={c.threshold}")
    return {"id": c.id, "threshold": c.threshold}


@router.delete("/classes/{class_id}", status_code=204)
def delete_class(class_id: int, db: Session = Depends(get_db), user: User = Depends(current_user)):
    c = own_class(db, user, class_id)
    name = c.name
    db.delete(c)
    db.commit()
    gallery.invalidate(class_id)
    audit(db, user, "class.delete", name)


# ------------------------------------------------------------------ students
@router.get("/classes/{class_id}/students")
def list_students(class_id: int, db: Session = Depends(get_db), user: User = Depends(current_user)):
    own_class(db, user, class_id)
    gallery.purge_demo_templates(db)
    counts: dict[int, int] = {}
    rows = db.query(FaceTemplate.student_id).join(Student).filter(Student.class_id == class_id).all()
    for (sid,) in rows:
        counts[sid] = counts.get(sid, 0) + 1
    studs = db.query(Student).filter_by(class_id=class_id).order_by(Student.roll_no).all()
    return [student_out(s, counts.get(s.id, 0)) for s in studs]


@router.post("/classes/{class_id}/students", status_code=201)
def add_student(class_id: int, body: StudentIn, db: Session = Depends(get_db), user: User = Depends(current_user)):
    own_class(db, user, class_id)
    st = Student(class_id=class_id, roll_no=body.roll_no.strip(), name=body.name.strip(), email=body.email)
    db.add(st)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "That roll number already exists in this class.")
    audit(db, user, "student.create", f"{st.roll_no} {st.name}")
    return student_out(st, 0)


@router.patch("/students/{student_id}")
def patch_student(student_id: int, body: StudentPatch, db: Session = Depends(get_db), user: User = Depends(current_user)):
    st = own_student(db, user, student_id)
    if body.roll_no is not None and body.roll_no.strip():
        st.roll_no = body.roll_no.strip()
    if body.name is not None and body.name.strip():
        st.name = body.name.strip()
    if "email" in body.model_fields_set:
        st.email = body.email
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "That roll number already exists in this class.")
    return student_out(st, db.query(FaceTemplate).filter_by(student_id=st.id).count())


@router.delete("/students/{student_id}", status_code=204)
def delete_student(student_id: int, db: Session = Depends(get_db), user: User = Depends(current_user)):
    """Right to erasure: the student, their attendance rows and all their face templates are removed."""
    st = own_student(db, user, student_id)
    cid, label = st.class_id, f"{st.roll_no} {st.name}"
    db.delete(st)
    db.commit()
    gallery.invalidate(cid)
    audit(db, user, "student.delete", label)


# ------------------------------------------------------------------ consent + enrolment
@router.post("/students/{student_id}/consent")
def give_consent(student_id: int, body: ConsentIn, db: Session = Depends(get_db), user: User = Depends(current_user)):
    st = own_student(db, user, student_id)
    if not body.agreed:
        raise HTTPException(400, "Consent must be given before a face can be enrolled.")
    st.consent_at, st.consent_note = utcnow(), body.note
    db.commit()
    audit(db, user, "consent.record", f"{st.roll_no} {st.name}: {body.note}")
    return student_out(st, db.query(FaceTemplate).filter_by(student_id=st.id).count())


_REASONS = {
    "too_far": "Move closer to the camera.", "blurry": "Hold still, the image is blurry.",
    "too_dark": "Too dark. Face a light.", "too_bright": "Too bright. Avoid a window behind or in front.",
    "tilted": "Keep your head level.",
}


@router.post("/students/{student_id}/enroll")
def enroll(student_id: int, body: FrameIn, db: Session = Depends(get_db), user: User = Depends(current_user)):
    """One call = one capture. Quality-checked, de-duplicated, and stored as an encrypted embedding only."""
    st = own_student(db, user, student_id)
    if not st.consent_at:
        raise HTTPException(409, "Record the student's consent first.")
    existing = db.query(FaceTemplate).filter_by(student_id=st.id).all()
    n = len(existing)
    if n >= config.MAX_TEMPLATES_PER_STUDENT:
        raise HTTPException(409, f"Already {n} shots stored (maximum). Delete the old ones to re-enrol.")
    try:
        rgb = fe.decode_image(body.image)
    except fe.FaceError as exc:
        raise HTTPException(400, str(exc))
    faces = fe.analyze(rgb, embed=True, max_faces=3)

    def reject(code: str, msg: str, face=None):
        return {"accepted": False, "reason": code, "message": msg, "templates": n,
                "face": face.public() if face else None}

    if not faces:
        return reject("no_face", "No face found. Look straight at the camera.")
    if len(faces) > 1:
        return reject("multiple_faces", "More than one face is visible. Only the student should be in view.")
    f = faces[0]
    if not f.usable:
        return reject(f.problems[0], _REASONS.get(f.problems[0], "Image quality too low."), f)
    mine = [v for v in (decrypt_vector(t.embedding_enc) for t in existing) if v is not None]
    if mine and min(float(np.linalg.norm(f.embedding - v)) for v in mine) < 0.05:
        return reject("duplicate", "Almost identical to a stored shot. Change your pose slightly.", f)
    if mine and float(np.mean([np.linalg.norm(f.embedding - v) for v in mine])) > 0.75:
        return reject("different_person", "This face does not look like the earlier shots. Is it the same student?", f)
    mat, owners = gallery.load(db, st.class_id)
    others = [(float(np.linalg.norm(mat[i] - f.embedding)), o) for i, o in enumerate(owners) if o != st.id]
    if others:
        dist, other_id = min(others)
        cls = db.get(ClassRoom, st.class_id)
        if dist < (cls.threshold or config.MATCH_THRESHOLD):
            other = db.get(Student, other_id)
            return reject("matches_other_student",
                          f"This face already belongs to {other.name} ({other.roll_no}). One person cannot be enrolled twice.", f)
    db.add(FaceTemplate(student_id=st.id, embedding_enc=encrypt_vector(f.embedding), yaw=f.yaw, sharpness=f.sharpness))
    db.commit()
    gallery.invalidate(st.class_id)
    audit(db, user, "face.enroll", f"{st.roll_no} {st.name} (shot {n + 1})")
    return {"accepted": True, "reason": "ok", "message": "Saved.", "templates": n + 1,
            "remaining": max(0, config.MAX_TEMPLATES_PER_STUDENT - (n + 1)), "face": f.public()}


@router.delete("/students/{student_id}/templates", status_code=204)
def erase_templates(student_id: int, db: Session = Depends(get_db), user: User = Depends(current_user)):
    st = own_student(db, user, student_id)
    db.query(FaceTemplate).filter_by(student_id=st.id).delete()
    db.query(Attendance).filter(Attendance.student_id == st.id).update({Attendance.snapshot_enc: None})
    db.commit()
    gallery.invalidate(st.class_id)
    audit(db, user, "face.erase", f"{st.roll_no} {st.name}")
