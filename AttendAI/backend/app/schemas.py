import re
from typing import Optional

from pydantic import BaseModel, Field, field_validator

_EMAIL = re.compile(r"^[^\s@<>,;]+@[^\s@<>,;]+\.[^\s@<>,;]+$")


def _clean_email(v: Optional[str]) -> Optional[str]:
    if v is None or not v.strip():
        return None
    v = v.strip().lower()
    if not _EMAIL.match(v) or len(v) > 200:
        raise ValueError("That email address does not look right.")
    return v


class LoginIn(BaseModel):
    email: str
    password: str = Field(min_length=1, max_length=200)

    @field_validator("email")
    @classmethod
    def _e(cls, v):
        return _clean_email(v) or ""


class RegisterIn(BaseModel):
    name: str = Field(min_length=2, max_length=120)
    email: str
    password: str = Field(min_length=8, max_length=200)
    access_code: str = ""

    @field_validator("email")
    @classmethod
    def _e(cls, v):
        return _clean_email(v) or ""


class ClassIn(BaseModel):
    code: str = Field(min_length=1, max_length=40)
    name: str = Field(min_length=2, max_length=160)
    threshold: Optional[float] = Field(default=None, ge=0.30, le=0.75)


class ClassPatch(BaseModel):
    code: Optional[str] = Field(default=None, max_length=40)
    name: Optional[str] = Field(default=None, max_length=160)
    threshold: Optional[float] = Field(default=None, ge=0.30, le=0.75)
    clear_threshold: bool = False


class StudentIn(BaseModel):
    roll_no: str = Field(min_length=1, max_length=40)
    name: str = Field(min_length=2, max_length=120)
    email: Optional[str] = None

    @field_validator("email")
    @classmethod
    def _e(cls, v):
        return _clean_email(v)


class StudentPatch(BaseModel):
    roll_no: Optional[str] = Field(default=None, max_length=40)
    name: Optional[str] = Field(default=None, max_length=120)
    email: Optional[str] = None

    @field_validator("email")
    @classmethod
    def _e(cls, v):
        return _clean_email(v)


class ConsentIn(BaseModel):
    agreed: bool
    note: str = Field(default="Given by the student in person", max_length=200)


class FrameIn(BaseModel):
    image: str = Field(min_length=20)


class SessionIn(BaseModel):
    class_id: int
    title: str = Field(min_length=2, max_length=160)
    mode: str = Field(default="classroom", pattern="^(classroom|secure)$")
    late_after_min: int = Field(default=10, ge=0, le=240)
    notify: bool = True
    capture_photos: bool = False


class ManualIn(BaseModel):
    status: str = Field(pattern="^(present|late|absent|excused)$")


class VerifyIn(BaseModel):
    token: str
    frames: list[str] = Field(min_length=4, max_length=16)


class PlaygroundEmbedIn(BaseModel):
    images: list[str] = Field(min_length=1, max_length=5)


class PlaygroundVerifyIn(BaseModel):
    enrolled: list[list[float]] = Field(min_length=1, max_length=12)
    image: str = Field(min_length=20)
    threshold: float = Field(default=0.5, ge=0.2, le=0.9)
