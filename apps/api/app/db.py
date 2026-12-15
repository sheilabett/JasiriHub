from collections.abc import Iterator
from functools import lru_cache

from fastapi import HTTPException
from sqlalchemy import create_engine, event, text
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


@lru_cache
def get_admin_engine() -> Engine:
    """Owner-privileged engine for platform-administrator tooling only (never used by request handlers)."""
    url = settings.migration_database_url or settings.database_url
    if not url:
        raise RuntimeError("MIGRATION_DATABASE_URL (or DATABASE_URL) is not configured")
    return create_engine(url, pool_pre_ping=True)


@lru_cache
def get_platform_engine() -> Engine:
    """Engine for the platform-admin console: the dedicated limited platform role (see provisioning.py)."""
    if not settings.platform_database_url:
        raise RuntimeError("PLATFORM_DATABASE_URL is not configured")
    kwargs: dict = {"pool_pre_ping": True}
    if settings.platform_database_url.startswith("postgresql"):
        kwargs["connect_args"] = {"prepare_threshold": None}
    return create_engine(settings.platform_database_url, **kwargs)


def get_platform_db() -> Iterator[Session]:
    """Session for the platform console; 503 when the console has not been enabled."""
    if not settings.platform_database_url:
        from app.errors import ApiError

        raise ApiError(503, "The platform console is not enabled on this server.", "platform_disabled")
    session = sessionmaker(bind=get_platform_engine(), expire_on_commit=False)()
    try:
        yield session
    finally:
        session.close()


def get_db() -> Iterator[Session]:
    """FastAPI dependency yielding a session; 503 when no database is configured."""
    if not settings.database_url:
        raise HTTPException(status_code=503, detail="Service temporarily unavailable")
    session = sessionmaker(bind=get_engine(), expire_on_commit=False)()
    try:
        yield session
    finally:
        session.close()


@event.listens_for(Session, "after_begin")
def _apply_tenant_context(session: Session, transaction, connection) -> None:
    """Re-apply the tenant for row-level security at the start of every transaction (PostgreSQL)."""
    tenant_id = session.info.get("tenant_id")
    if tenant_id and connection.dialect.name == "postgresql":
        connection.execute(text("select set_config('app.tenant_id', :t, true)"), {"t": tenant_id})


def set_tenant_context(session: Session, tenant_id: str) -> None:
    """Scope this session, including the transaction already open, to one tenant."""
    session.info["tenant_id"] = tenant_id
    if session.get_bind().dialect.name == "postgresql":
        session.execute(text("select set_config('app.tenant_id', :t, true)"), {"t": tenant_id})
