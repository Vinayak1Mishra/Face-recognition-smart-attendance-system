"""Reports, ML Lab, email outbox, audit trail."""
from fastapi import APIRouter, Depends, HTTPException, Response
from sqlalchemy.orm import Session

from .. import config
from ..database import get_db
from ..models import AuditLog, EmailOutbox, FaceTemplate, Student, User
from ..security import current_user, require_admin
from ..services import face_engine as fe
from ..services import mailer, reports
from ..services.attendance import iso
from .classes import own_class

router = APIRouter(tags=["insights"])


@router.get("/reports/overview")
def overview(db: Session = Depends(get_db), user: User = Depends(current_user)):
    return reports.overview(db, user)


@router.get("/reports/class/{class_id}")
def class_report(class_id: int, db: Session = Depends(get_db), user: User = Depends(current_user)):
    own_class(db, user, class_id)
    return reports.class_matrix(db, class_id)


@router.get("/reports/class/{class_id}/export.csv")
def class_csv(class_id: int, db: Session = Depends(get_db), user: User = Depends(current_user)):
    cls = own_class(db, user, class_id)
    safe = "".join(c if c.isalnum() else "-" for c in cls.code)[:30] or "class"
    return Response(reports.class_csv(db, class_id), media_type="text/csv",
                    headers={"Content-Disposition": f'attachment; filename="attendance-{safe}.csv"'})


@router.get("/ml/status")
def ml_status():
    """Public: what the models are and how fast they are running right now."""
    return {"engine": fe.model_info(), "latency": fe.stats.snapshot(),
            "settings": {"match_threshold": config.MATCH_THRESHOLD, "match_margin": config.MATCH_MARGIN,
                         "max_templates_per_student": config.MAX_TEMPLATES_PER_STUDENT,
                         "max_image_side": fe.MAX_IMAGE_SIDE},
            "privacy": {"stores_photos": False, "stores": "128-number embeddings, encrypted at rest",
                        "demo_mode": config.DEMO_MODE,
                        "demo_template_ttl_minutes": config.DEMO_TEMPLATE_TTL_MINUTES if config.DEMO_MODE else None}}


@router.get("/ml/calibration")
def calibration(class_id: int | None = None, db: Session = Depends(get_db), user: User = Depends(current_user)):
    ids = [own_class(db, user, class_id).id] if class_id else reports.visible_class_ids(db, user)
    return reports.calibration(db, ids)


@router.get("/email/outbox")
def outbox(db: Session = Depends(get_db), user: User = Depends(current_user)):
    rows = db.query(EmailOutbox).order_by(EmailOutbox.id.desc()).limit(60).all()
    return {"provider": mailer.provider(),
            "items": [{"id": r.id, "to": r.to_email, "subject": r.subject, "body": r.body, "kind": r.kind,
                       "provider": r.provider, "status": r.status, "error": r.error, "created_at": iso(r.created_at)}
                      for r in rows]}


@router.post("/email/test")
def email_test(db: Session = Depends(get_db), user: User = Depends(current_user)):
    row = mailer.send(db, user.email, "AttendAI test message",
                      f"Hi {user.name},\n\nThis is a test message from AttendAI. If you can read it, email is working.\n", kind="test")
    return {"status": row.status, "provider": row.provider, "error": row.error}


@router.get("/audit")
def audit(db: Session = Depends(get_db), user: User = Depends(require_admin)):
    rows = db.query(AuditLog).order_by(AuditLog.id.desc()).limit(80).all()
    return [{"id": r.id, "user_id": r.user_id, "action": r.action, "detail": r.detail, "at": iso(r.created_at)} for r in rows]


@router.get("/privacy")
def privacy(db: Session = Depends(get_db), user: User = Depends(current_user)):
    return {"stores_photos": False, "templates": db.query(FaceTemplate).count(),
            "students_with_consent": db.query(Student).filter(Student.consent_at.isnot(None)).count(),
            "demo_mode": config.DEMO_MODE}
