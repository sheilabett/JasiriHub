from collections.abc import Callable
from dataclasses import dataclass, field

from fastapi import Depends, Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db import get_db, set_tenant_context
from app.errors import ApiError
from app.models import Membership, Tenant, TenantService, User
from app.security import AuthNotConfigured, decode_token

OWNER = ("owner",)
WRITERS = ("owner", "staff")
ANY_ROLE = ("owner", "staff", "read_only")


@dataclass
class AuthContext:
    user: User
    tenant: Tenant
    role: str
    services: set[str] = field(default_factory=set)
    restriction: str | None = None  # 'pending' | 'trial_expired': may sign in, may not operate


def _load_context(request: Request, db: Session) -> AuthContext:
    header = request.headers.get("authorization", "")
    scheme, _, token = header.partition(" ")
    if scheme.lower() != "bearer" or not token:
        raise ApiError(401, "Sign in to continue.", "not_authenticated", {"WWW-Authenticate": "Bearer"})
    try:
        claims = decode_token(token, "access")
    except AuthNotConfigured:
        raise ApiError(503, "Sign-in is not available yet.", "auth_not_configured") from None
    if claims is None:
        raise ApiError(
            401,
            "Your session has expired. Please sign in again.",
            "invalid_token",
            {"WWW-Authenticate": "Bearer"},
        )

    row = db.execute(
        select(User, Tenant, Membership)
        .join(Membership, Membership.user_id == User.id)
        .join(Tenant, Tenant.id == Membership.tenant_id)
        .where(User.id == claims["sub"], Tenant.id == claims.get("tid"))
    ).first()
    if row is None:
        raise ApiError(401, "Your session is no longer valid.", "invalid_token")
    user, tenant, membership = row
    if user.status != "active" or membership.status != "active" or tenant.status not in ("active", "pending"):
        raise ApiError(403, "This account is not active.", "account_inactive")

    set_tenant_context(db, tenant.id)
    services = set(db.scalars(select(TenantService.service_key).where(TenantService.tenant_id == tenant.id)))
    return AuthContext(
        user=user,
        tenant=tenant,
        role=membership.role,
        services=services,
        restriction=tenant.restriction(),
    )


def current_context(request: Request, db: Session = Depends(get_db)) -> AuthContext:
    """Authenticated context. Allowed even while a password change is pending."""
    return _load_context(request, db)


def active_context(ctx: AuthContext = Depends(current_context)) -> AuthContext:
    if ctx.user.must_change_password:
        raise ApiError(403, "You must change your temporary password first.", "password_change_required")
    if ctx.restriction == "pending":
        raise ApiError(
            403,
            "Your business is waiting for approval. You can sign in, but not use it yet.",
            "account_pending",
        )
    if ctx.restriction == "trial_expired":
        raise ApiError(
            403, "Your free trial has ended. Contact us to continue with a paid plan.", "trial_expired"
        )
    return ctx


def access(roles: tuple[str, ...] = ANY_ROLE, service: str | None = None) -> Callable[..., AuthContext]:
    """Dependency: signed-in, password settled, role permitted, and (optionally) service enabled."""

    def dependency(ctx: AuthContext = Depends(active_context)) -> AuthContext:
        if ctx.role not in roles:
            raise ApiError(403, "You do not have permission to do this.", "forbidden")
        if service is not None and service not in ctx.services:
            raise ApiError(403, "This service is not enabled for your business.", "service_not_enabled")
        return ctx

    return dependency
