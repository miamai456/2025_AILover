from sqlalchemy import create_engine
from sqlalchemy import text
from sqlalchemy.ext.declarative import declarative_base
from sqlalchemy.orm import sessionmaker
from app.core.config import (
    DATABASE_URL,
    DB_AUTO_CREATE,
    DB_MAX_OVERFLOW,
    DB_POOL_RECYCLE_SECONDS,
    DB_POOL_SIZE,
    DB_POOL_TIMEOUT_SECONDS,
    is_sqlite,
    validate_database_config,
)

Base = declarative_base()

_connect_args = {"check_same_thread": False} if is_sqlite() else {}
_engine_kwargs = {
    "pool_pre_ping": True,
    "connect_args": _connect_args,
}

if not is_sqlite():
    _engine_kwargs.update(
        {
            "pool_size": DB_POOL_SIZE,
            "max_overflow": DB_MAX_OVERFLOW,
            "pool_recycle": DB_POOL_RECYCLE_SECONDS,
            "pool_timeout": DB_POOL_TIMEOUT_SECONDS,
        }
    )

engine = create_engine(DATABASE_URL, **_engine_kwargs)
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def init_db():
    from . import user, conversation  # noqa: F401
    Base.metadata.create_all(bind=engine)


def ensure_database_ready():
    validate_database_config()
    with engine.connect() as conn:
        conn.execute(text("SELECT 1"))
    if DB_AUTO_CREATE:
        init_db()
