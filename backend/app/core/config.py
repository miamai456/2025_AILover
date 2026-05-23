import os
from pathlib import Path

from dotenv import load_dotenv


load_dotenv(Path(__file__).resolve().parents[3] / ".env")


def _int_env(name: str, default: int) -> int:
    try:
        return int(os.getenv(name, str(default)))
    except ValueError:
        return default


APP_ENV = os.getenv("APP_ENV", "development").lower()
IS_PRODUCTION = APP_ENV in {"production", "prod"}
DATABASE_URL = os.getenv(
    "DATABASE_URL",
    "postgresql+psycopg://postgres:123456@127.0.0.1:5432/postgres",
)
REDIS_URL = os.getenv("REDIS_URL", "")

DB_POOL_SIZE = _int_env("DB_POOL_SIZE", 5)
DB_MAX_OVERFLOW = _int_env("DB_MAX_OVERFLOW", 10)
DB_POOL_RECYCLE_SECONDS = _int_env("DB_POOL_RECYCLE_SECONDS", 1800)
DB_POOL_TIMEOUT_SECONDS = _int_env("DB_POOL_TIMEOUT_SECONDS", 30)

DB_AUTO_CREATE = os.getenv("DB_AUTO_CREATE", "false").lower() == "true"
ALLOW_SQLITE = os.getenv("ALLOW_SQLITE", "false").lower() == "true"


def is_sqlite() -> bool:
    return DATABASE_URL.startswith("sqlite")


def validate_database_config() -> None:
    if IS_PRODUCTION and is_sqlite():
        raise RuntimeError("SQLite is not allowed when APP_ENV=production.")
    if is_sqlite() and not ALLOW_SQLITE:
        raise RuntimeError(
            "SQLite is disabled by default. Set DATABASE_URL to PostgreSQL, "
            "or set ALLOW_SQLITE=true for local experiments."
        )


def validate_redis_config() -> None:
    if IS_PRODUCTION and not REDIS_URL:
        raise RuntimeError("REDIS_URL is required when APP_ENV=production.")
