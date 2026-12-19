from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from .. import config
from ..database import get_db
from ..models import AuditLog, User
from ..schemas import LoginIn, RegisterIn
from ..security import current_user, hash_password, make_token, verify_password

router = APIRouter(prefix="/auth", tags=["auth"])


def user_out(u: User) -> dict:
    return {"id": u.id, "name": u.name, "email": u.email, "role": u.role}


@router.post("/login")
def login(body: LoginIn, db: Session = Depends(get_db)):
    u = db.query(User).filter(User.email == body.email).first()
    if not u or not verify_password(body.password, u.password_hash):
        raise HTTPException(401, "Wrong email or password.")
    db.add(AuditLog(user_id=u.id, action="login", detail=u.email))
    db.commit()
    return {"token": make_token({"sub": str(u.id), "kind": "access"}), "user": user_out(u)}


@router.post("/register", status_code=201)
def register(body: RegisterIn, db: Session = Depends(get_db)):
    if config.STAFF_ACCESS_CODE and body.access_code != config.STAFF_ACCESS_CODE:
        raise HTTPException(403, "A valid staff access code is required to create an account.")
    if db.query(User).filter(User.email == body.email).first():
        raise HTTPException(409, "That email is already registered.")
    u = User(email=body.email, name=body.name.strip(), role="teacher", password_hash=hash_password(body.password))
    db.add(u)
    db.commit()
    return {"token": make_token({"sub": str(u.id), "kind": "access"}), "user": user_out(u)}


@router.get("/me")
def me(user: User = Depends(current_user)):
    return user_out(user)
