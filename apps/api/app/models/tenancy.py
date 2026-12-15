from datetime import datetime

from sqlalchemy import Boolean, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base
from app.models._common import new_id, tz_datetime, utcnow

ROLES = ("owner", "staff", "read_only")


class Tenant(Base):
    __tablename__ = "tenants"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    name: Mapped[str] = mapped_column(String(200))
    slug: Mapped[str] = mapped_column(String(60), unique=True)
    status: Mapped[str] = mapped_column(String(20), default="active")  # active | suspended
    currency: Mapped[str] = mapped_column(String(3), default="KES")
    timezone: Mapped[str] = mapped_column(String(60), default="Africa/Nairobi")
    default_language: Mapped[str] = mapped_column(String(5), default="en")  # en | sw
    contact_phone: Mapped[str | None] = mapped_column(String(25), nullable=True)
    contact_email: Mapped[str | None] = mapped_column(String(254), nullable=True)
    address: Mapped[str | None] = mapped_column(String(500), nullable=True)
    business_hours: Mapped[str | None] = mapped_column(Text, nullable=True)
    reservation_window_hours: Mapped[int] = mapped_column(Integer, default=24)
    created_at: Mapped[datetime] = mapped_column(tz_datetime(), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(tz_datetime(), default=utcnow, onupdate=utcnow)


class User(Base):
    """Platform identity. Global (not tenant-scoped); tenant access comes from memberships."""

    __tablename__ = "users"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    email: Mapped[str] = mapped_column(String(254), unique=True)
    name: Mapped[str] = mapped_column(String(200))
    password_hash: Mapped[str] = mapped_column(String(255))
    status: Mapped[str] = mapped_column(String(20), default="active")  # active | disabled
    must_change_password: Mapped[bool] = mapped_column(Boolean, default=True)
    failed_login_count: Mapped[int] = mapped_column(Integer, default=0)
    locked_until: Mapped[datetime | None] = mapped_column(tz_datetime(), nullable=True)
    mfa_enabled: Mapped[bool] = mapped_column(Boolean, default=False)
    mfa_secret_enc: Mapped[str | None] = mapped_column(String(300), nullable=True)
    mfa_last_step: Mapped[int | None] = mapped_column(Integer, nullable=True)
    last_login_at: Mapped[datetime | None] = mapped_column(tz_datetime(), nullable=True)
    phone_e164: Mapped[str | None] = mapped_column(String(20), nullable=True)
    invite_token_hash: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    invite_expires_at: Mapped[datetime | None] = mapped_column(tz_datetime(), nullable=True)
    created_at: Mapped[datetime] = mapped_column(tz_datetime(), default=utcnow)


class Membership(Base):
    __tablename__ = "tenant_users"
    __table_args__ = (UniqueConstraint("tenant_id", "user_id"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    tenant_id: Mapped[str] = mapped_column(ForeignKey("tenants.id"), index=True)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"), index=True)
    role: Mapped[str] = mapped_column(String(20))  # owner | staff | read_only
    status: Mapped[str] = mapped_column(String(20), default="active")  # active | disabled
    created_at: Mapped[datetime] = mapped_column(tz_datetime(), default=utcnow)


class RefreshSession(Base):
    __tablename__ = "refresh_sessions"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"), index=True)
    tenant_id: Mapped[str] = mapped_column(ForeignKey("tenants.id"))
    family_id: Mapped[str] = mapped_column(String(36), index=True)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    created_at: Mapped[datetime] = mapped_column(tz_datetime(), default=utcnow)
    expires_at: Mapped[datetime] = mapped_column(tz_datetime())
    used_at: Mapped[datetime | None] = mapped_column(tz_datetime(), nullable=True)
    revoked_at: Mapped[datetime | None] = mapped_column(tz_datetime(), nullable=True)
    user_agent: Mapped[str | None] = mapped_column(String(200), nullable=True)


class TenantService(Base):
    """A service (module) a tenant has been granted. Only the platform administrator can change this."""

    __tablename__ = "tenant_services"
    __table_args__ = (UniqueConstraint("tenant_id", "service_key"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    tenant_id: Mapped[str] = mapped_column(ForeignKey("tenants.id"), index=True)
    service_key: Mapped[str] = mapped_column(String(40))
    enabled_at: Mapped[datetime] = mapped_column(tz_datetime(), default=utcnow)
