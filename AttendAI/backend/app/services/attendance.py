"""Marking attendance and closing sessions."""
from datetime import timedelta

from sqlalchemy.orm import Session

from ..models import Attendance, AttendanceSession, ClassRoom, Student, User, utcnow
from ..security import encrypt_blob
from . import mailer


def iso(dt) -> str | None:
    return dt.isoformat(timespec="seconds") + "Z" if dt else None


def status_for_now(sess: AttendanceSession) -> str:
    return "late" if utcnow() > sess.started_at + timedelta(minutes=sess.late_after_min) else "present"


def mark(db: Session, sess: AttendanceSession, student: Student, *, method: str, distance: float | None = None,
         liveness: bool = False, status: str | None = None,
         snapshot: bytes | None = None) -> tuple[Attendance, bool]:
    """Idempotent. Returns (record, newly_created). A second sighting never changes the first time."""
    rec = db.query(Attendance).filter_by(session_id=sess.id, student_id=student.id).first()
    if rec:
        return rec, False
    rec = Attendance(session_id=sess.id, student_id=student.id, status=status or status_for_now(sess),
                     method=method, distance=distance, liveness=liveness, marked_at=utcnow(),
                     snapshot_enc=encrypt_blob(snapshot) if snapshot else None)
    db.add(rec)
    db.commit()
    return rec, True


def notify_present(db: Session, sess: AttendanceSession, student: Student, rec: Attendance):
    if sess.notify and student.email:
        subject, body = mailer.present_notice(student.name, sess.classroom.name, sess.title, rec.status,
                                              rec.marked_at.strftime("%Y-%m-%d %H:%M"))
        mailer.send(db, student.email, subject, body, kind="present")


def close_session(db: Session, sess: AttendanceSession, teacher: User | None) -> dict:
    """Mark everyone not seen as absent, stamp the end time, email the teacher a summary."""
    if sess.status == "closed":
        return counts(db, sess)
    students = db.query(Student).filter_by(class_id=sess.class_id).all()
    seen = {r.student_id for r in db.query(Attendance).filter_by(session_id=sess.id).all()}
    absentees = []
    for s in students:
        if s.id not in seen:
            db.add(Attendance(session_id=sess.id, student_id=s.id, status="absent", method="auto", marked_at=utcnow()))
            absentees.append(s)
    sess.status, sess.ended_at = "closed", utcnow()
    db.commit()
    c = counts(db, sess)
    cls: ClassRoom = sess.classroom
    if teacher and teacher.email:
        from . import report
        report.send_report(db, sess, report.report_recipient(teacher), teacher.name, kind="report")
    if sess.notify:
        for s in absentees:
            if s.email:
                subject, body = mailer.absent_notice(s.name, cls.name, sess.title)
                mailer.send(db, s.email, subject, body, kind="absent")
    return c


def counts(db: Session, sess: AttendanceSession) -> dict:
    recs = db.query(Attendance).filter_by(session_id=sess.id).all()
    out = {"present": 0, "late": 0, "absent": 0, "excused": 0}
    for r in recs:
        out[r.status] = out.get(r.status, 0) + 1
    total = db.query(Student).filter_by(class_id=sess.class_id).count()
    out["total"] = total
    out["marked"] = out["present"] + out["late"]
    out["rate"] = round(100 * out["marked"] / total, 1) if total else 0.0
    return out


def counts_from_rows(rows: list[dict]) -> dict:
    out = {"present": 0, "late": 0, "absent": 0, "excused": 0}
    for r in rows:
        if r["status"] in out:
            out[r["status"]] += 1
    out["total"] = len(rows)
    out["rate"] = round(100 * (out["present"] + out["late"]) / len(rows), 1) if rows else 0.0
    return out
