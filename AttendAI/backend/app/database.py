from sqlalchemy import create_engine, event
from sqlalchemy.orm import DeclarativeBase, sessionmaker

from . import config


class Base(DeclarativeBase):
    pass


def _engine():
    if config.IS_POSTGRES:
        # Serverless: few connections per instance, recycle quickly, test before use.
        small = config.IS_VERCEL
        return create_engine(config.DATABASE_URL, pool_pre_ping=True,
                             pool_size=3 if small else 5, max_overflow=2 if small else 10,
                             pool_recycle=240 if small else 1800, pool_timeout=30)
    eng = create_engine(config.DATABASE_URL, connect_args={"check_same_thread": False})

    @event.listens_for(eng, "connect")
    def _fk(dbapi_conn, _):  # SQLite ignores foreign keys unless asked
        dbapi_conn.execute("PRAGMA foreign_keys=ON")
    return eng


engine = _engine()
SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
