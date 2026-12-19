import base64
import hashlib
from datetime import datetime, timedelta, timezone

import bcrypt
import jwt
from cryptography.fernet import Fernet, InvalidToken
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from . import config
from .database import get_db
from .models import User

ALGO = "HS256"
bearer = HTTPBearer(auto_error=False)


def hash_password(pw: str) -> str:
    return bcrypt.hashpw(pw.encode()[:72], bcrypt.gensalt(rounds=10)).decode()


def verify_password(pw: str, hashed: str) -> bool:
    try:
        return bcrypt.checkpw(pw.encode()[:72], hashed.encode())
    except ValueError:
        return False


def make_token(payload: dict, minutes: int | None = None) -> str:
    exp = datetime.now(timezone.utc) + timedelta(minutes=minutes or config.TOKEN_MINUTES)
    return jwt.encode({**payload, "exp": exp}, config.SECRET_KEY, algorithm=ALGO)


def read_token(token: str) -> dict:
    return jwt.decode(token, config.SECRET_KEY, algorithms=[ALGO])


def current_user(creds: HTTPAuthorizationCredentials | None = Depends(bearer), db: Session = Depends(get_db)) -> User:
    if not creds:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Please sign in.")
    try:
        data = read_token(creds.credentials)
        if data.get("kind") != "access":
            raise jwt.InvalidTokenError("wrong token kind")
        user = db.get(User, int(data["sub"]))
    except (jwt.PyJWTError, KeyError, ValueError):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Session expired. Please sign in again.")
    if not user:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Account not found.")
    return user


def require_admin(user: User = Depends(current_user)) -> User:
    if user.role != "admin":
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Admin only.")
    return user


# ---- encryption of face templates at rest (Fernet = AES-128-CBC + HMAC), key derived from SECRET_KEY
def _fernet() -> Fernet:
    key = base64.urlsafe_b64encode(hashlib.sha256(("templates::" + config.SECRET_KEY).encode()).digest())
    return Fernet(key)


def encrypt_vector(vec) -> str:
    import numpy as np
    raw = np.asarray(vec, dtype="<f4").tobytes()
    return _fernet().encrypt(raw).decode()


def decrypt_vector(token: str):
    import numpy as np
    try:
        return np.frombuffer(_fernet().decrypt(token.encode()), dtype="<f4").copy()
    except InvalidToken:
        return None   # key changed: the template is unreadable, treat as missing


def encrypt_blob(raw: bytes) -> str:
    return _fernet().encrypt(raw).decode()


def decrypt_blob(token: str):
    try:
        return _fernet().decrypt(token.encode())
    except InvalidToken:
        return None
