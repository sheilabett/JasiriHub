from collections.abc import Iterator
from functools import lru_cache

from fastapi import HTTPException
from sqlalchemy import create_engine
from sqlalchemy.engine import Engine
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from app.config import settings


class Base(DeclarativeBase):
    pass


@lru_cache
def get_engine() -> Engine:
    if not settings.database_url:
        raise RuntimeError("DATABASE_URL is not configured")
    kwargs: dict = {"pool_pre_ping": True}
    if settings.database_url.startswith("postgresql"):
        # Required for pooled connections (e.g. Supabase pooler in transaction mode); harmless otherwise.
        kwargs["connect_args"] = {"prepare_threshold": None}
    return create_engine(settings.database_url, **kwargs)


def get_db() -> Iterator[Session]:
    """FastAPI dependency yielding a session; 503 when no database is configured."""
    if not settings.database_url:
        raise HTTPException(status_code=503, detail="Service temporarily unavailable")
    session = sessionmaker(bind=get_engine(), expire_on_commit=False)()
    try:
        yield session
    finally:
        session.close()
