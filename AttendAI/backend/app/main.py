"""AttendAI API. Same file runs locally (uvicorn) and on Vercel (api/index.py imports `app`)."""
import logging
import threading
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import APIRouter, FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.concurrency import run_in_threadpool
from sqlalchemy import text

from . import config
from .database import Base, SessionLocal, engine
from . import models  # noqa: F401  (registers tables)
from .routes import auth, classes, insights, playground, sessions
from .seed import seed

log = logging.getLogger("attendai")
_ready = threading.Event()
_ready_lock = threading.Lock()
_ADVISORY_KEY = 727275          # several cold instances may start at once: only one may create/seed


def prepare_database():
    with engine.begin() as conn:
        if config.IS_POSTGRES:
            conn.execute(text("SELECT pg_advisory_xact_lock(:k)"), {"k": _ADVISORY_KEY})
        Base.metadata.create_all(conn)
    if config.SEED_DEMO_DATA:
        with engine.begin() as conn:
            if config.IS_POSTGRES:
                conn.execute(text("SELECT pg_advisory_xact_lock(:k)"), {"k": _ADVISORY_KEY})
        db = SessionLocal()
        try:
            seed(db)
        finally:
            db.close()


def ensure_ready():
    if _ready.is_set():
        return
    with _ready_lock:
        if not _ready.is_set():
            prepare_database()
            _ready.set()


@asynccontextmanager
async def lifespan(_: FastAPI):
    if not config.IS_VERCEL:             # locally: fail loudly at start-up. On Vercel: first request does it.
        ensure_ready()
    if config.IS_VERCEL and not config.IS_POSTGRES:
        log.warning("No DATABASE_URL: using temporary SQLite. Add a Neon Postgres database in Vercel Storage.")
    yield


app = FastAPI(title="AttendAI", version="1.0.0", lifespan=lifespan, docs_url="/api/docs", redoc_url=None,
              openapi_url="/api/openapi.json",
              description="Face-recognition attendance: detection, 128-d embeddings, liveness challenge, analytics.")
app.add_middleware(CORSMiddleware, allow_origins=config.CORS_ORIGINS, allow_methods=["*"], allow_headers=["*"])

_OPEN_PATHS = ("/api/health", "/api/ml/status", "/api/docs", "/api/openapi.json")


@app.middleware("http")
async def database_ready(request: Request, call_next):
    if not _ready.is_set() and request.url.path.startswith("/api") and request.url.path not in _OPEN_PATHS:
        try:
            await run_in_threadpool(ensure_ready)
        except Exception as exc:  # noqa: BLE001
            log.exception("database not ready")
            return JSONResponse({"detail": "The database is not reachable yet. On Vercel, add a Neon Postgres database "
                                           "under Storage and redeploy.", "error": type(exc).__name__}, status_code=503)
    return await call_next(request)


api = APIRouter(prefix="/api")
for r in (auth.router, classes.router, sessions.router, insights.router, playground.router):
    api.include_router(r)


@api.get("/health", tags=["system"])
def health():
    db_state = "unknown"
    try:
        with engine.connect() as c:
            c.execute(text("SELECT 1"))
        db_state = "ok"
    except Exception as exc:  # noqa: BLE001
        db_state = f"error: {type(exc).__name__}"
    return {"status": "ok" if db_state == "ok" else "degraded", "database": "PostgreSQL" if config.IS_POSTGRES else "SQLite",
            "database_state": db_state, "database_is_temporary": config.DATABASE_IS_TEMPORARY, "vercel": config.IS_VERCEL,
            "demo_mode": config.DEMO_MODE, "version": app.version}


app.include_router(api)

# Local convenience: serve the built frontend from the same process (Vercel serves it from its CDN instead).
_DIST = Path(__file__).resolve().parents[2] / "frontend" / "dist"
if _DIST.is_dir() and not config.IS_VERCEL:
    @app.get("/{path:path}", include_in_schema=False)
    def spa(path: str):
        if path.startswith("api"):
            return JSONResponse({"detail": "Not found"}, status_code=404)
        f = (_DIST / path).resolve()
        if path and f.is_file() and _DIST in f.parents:
            return FileResponse(f)
        return FileResponse(_DIST / "index.html")
