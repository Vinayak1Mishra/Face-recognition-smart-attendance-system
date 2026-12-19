"""Settings. Everything has a safe default, so the app starts with zero configuration."""
import hashlib
import os
from pathlib import Path
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

BASE_DIR = Path(__file__).resolve().parent
IS_VERCEL = bool(os.getenv("VERCEL"))
ENVIRONMENT = os.getenv("ENVIRONMENT", "production" if IS_VERCEL else "development")


def _flag(name: str, default: bool) -> bool:
    raw = os.getenv(name)
    if raw is None or raw.strip() == "":
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


def _database_url() -> str:
    url = (os.getenv("DATABASE_URL") or os.getenv("POSTGRES_URL") or os.getenv("POSTGRES_PRISMA_URL") or "").strip()
    if url:
        if url.startswith("postgres://"):
            url = "postgresql://" + url[len("postgres://"):]
        if not url.startswith("postgresql"):
            return url
        parts = urlsplit(url)
        # psycopg2 rejects some pooler-only query options that Vercel adds
        query = [(k, v) for k, v in parse_qsl(parts.query) if k.lower() not in {"pgbouncer", "supa", "schema"}]
        return urlunsplit((parts.scheme, parts.netloc, parts.path, urlencode(query), parts.fragment))
    # SQLite: fine locally; on Vercel the disk is temporary, so this is only a last resort.
    path = "/tmp/attendai.db" if IS_VERCEL else str(BASE_DIR.parent / "attendai.db")
    return f"sqlite:///{path}"


DATABASE_URL = _database_url()
IS_POSTGRES = DATABASE_URL.startswith("postgresql")
DATABASE_IS_TEMPORARY = IS_VERCEL and not IS_POSTGRES

SECRET_KEY = os.getenv("SECRET_KEY", "").strip()
if not SECRET_KEY:
    # Stable across serverless instances when a database is attached; random-looking otherwise.
    SECRET_KEY = hashlib.sha256(("attendai::" + DATABASE_URL).encode()).hexdigest() if IS_POSTGRES else "dev-only-change-me-" + "x" * 24
SECRET_KEY_IS_DEFAULT = not os.getenv("SECRET_KEY", "").strip()

TOKEN_MINUTES = int(os.getenv("ACCESS_TOKEN_MINUTES", "720"))
STAFF_ACCESS_CODE = os.getenv("STAFF_ACCESS_CODE", "").strip()   # if set, required to register a teacher account

SEED_DEMO_DATA = _flag("SEED_DEMO_DATA", True)
# Demo mode deletes face templates automatically so a public demo never keeps strangers' biometrics.
DEMO_MODE = _flag("DEMO_MODE", SEED_DEMO_DATA)
DEMO_TEMPLATE_TTL_MINUTES = int(os.getenv("DEMO_TEMPLATE_TTL_MINUTES", "60"))

MATCH_THRESHOLD = float(os.getenv("MATCH_THRESHOLD", "0.50"))
MATCH_MARGIN = float(os.getenv("MATCH_MARGIN", "0.04"))
MAX_TEMPLATES_PER_STUDENT = int(os.getenv("MAX_TEMPLATES_PER_STUDENT", "8"))
MIN_TEMPLATES_FOR_RECOGNITION = 1

# Email: Resend (HTTP) > Gmail SMTP (app password) > outbox only (logged in the database, shown in the UI)
RESEND_API_KEY = os.getenv("RESEND_API_KEY", "").strip()
GMAIL_USER = os.getenv("GMAIL_USER", "").strip()
GMAIL_APP_PASSWORD = os.getenv("GMAIL_APP_PASSWORD", "").replace(" ", "").strip()
EMAIL_FROM = os.getenv("EMAIL_FROM", "AttendAI <onboarding@resend.dev>")
# Never email the seeded demo students (their addresses are fake); real students get real mail.
DEMO_EMAIL_SUFFIXES = ("@example.com", ".demo")

# Attendance report email. REPORT_TO overrides the teacher's own address.
REPORT_TO = os.getenv("REPORT_TO", "").strip()
# Face snapshots (optional, per session) are kept encrypted only this long, then deleted.
SNAPSHOT_TTL_HOURS = int(os.getenv("SNAPSHOT_TTL_HOURS", "2" if DEMO_MODE else "48"))

CORS_ORIGINS = [o.strip() for o in os.getenv("CORS_ORIGINS", "*").split(",") if o.strip()]
