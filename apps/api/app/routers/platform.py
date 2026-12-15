"""Platform-administrator console API.

Separate from the tenant API in every way that matters: its own identity table, its own token type, its own
database role, mandatory two-step verification, and no way to create administrators over the web.
Everything here answers 503 until PLATFORM_DATABASE_URL is configured.
"""

import logging
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta

from fastapi import APIRouter, BackgroundTasks, Depends, Query, Request
from pydantic import BaseModel, ConfigDict, EmailStr, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app import audit, notifications, platform_ops, security
from app.config import settings
from app.db import get_platform_db
from app.errors import ApiError
from app.models import AuditLog, Membership, PlatformAdmin, Tenant, TenantService, User
from app.platform_ops import PlatformError
from app.ratelimit import SlidingWindowLimiter
from app.service_catalog import SERVICES

logger = logging.getLogger("jasirihub.platform")
router = APIRouter(prefix="/api/v1/platform", tags=["platform"])
platform_limiter = SlidingWindowLimiter()
_GENERIC = "Invalid email or password."


# ---- schemas ---------------------------------------------------------------------------------
class _In(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class LoginIn(_In):
    email: EmailStr
    password: str = Field(min_length=1, max_length=200)


class MfaVerifyIn(_In):
    mfa_token: str = Field(min_length=20, max_length=2000)
    code: str = Field(min_length=6, max_length=10)


class MfaCodeIn(_In):
    code: str = Field(min_length=6, max_length=10)


class ChangePasswordIn(_In):
    current_password: str = Field(min_length=1, max_length=200)
    new_password: str = Field(min_length=1, max_length=200)


class TenantCreateIn(_In):
    name: str = Field(min_length=1, max_length=200)
    slug: str = Field(min_length=3, max_length=60)
    services: list[str] = Field(default_factory=list, max_length=20)
    owner_email: str = Field(min_length=3, max_length=254)
    owner_name: str = Field(min_length=1, max_length=200)
    owner_phone: str | None = Field(default=None, max_length=30)
    contact_phone: str | None = Field(default=None, max_length=30)
    contact_email: str | None = Field(default=None, max_length=254)


class ServicesIn(_In):
    services: list[str] = Field(max_length=20)


class StatusIn(_In):
    status: str = Field(min_length=1, max_length=20)


class RejectIn(_In):
    reason: str | None = Field(default=None, max_length=300)


class PaymentIn(_In):
    payment_reference: str | None = Field(default=None, max_length=100)


class OwnerIn(_In):
    email: str = Field(min_length=3, max_length=254)
    name: str = Field(min_length=1, max_length=200)
    phone: str | None = Field(default=None, max_length=30)


# ---- helpers ---------------------------------------------------------------------------------
def _now() -> datetime:
    return datetime.now(UTC)


def _aware(value: datetime) -> datetime:
    return value if value.tzinfo else value.replace(tzinfo=UTC)


def _require_configured() -> None:
    if not security.auth_configured():
        raise ApiError(503, "Sign-in is not available yet.", "auth_not_configured")


@contextmanager
def _problems():
    try:
        yield
    except PlatformError as exc:
        raise ApiError(exc.status, exc.message, exc.code) from None


def _admin_dict(admin: PlatformAdmin) -> dict:
    return {
        "id": admin.id,
        "email": admin.email,
        "name": admin.name,
        "mfa_enabled": admin.mfa_enabled,
        "must_change_password": admin.must_change_password,
    }


def _scope(admin: PlatformAdmin) -> str:
    return "full" if admin.mfa_enabled and not admin.must_change_password else "setup"


def _token_response(admin: PlatformAdmin) -> dict:
    scope = _scope(admin)
    token, ttl = security.create_platform_token(admin.id, scope)
    return {
        "access_token": token,
        "token_type": "Bearer",
        "expires_in": ttl,
        "scope": scope,
        "admin": _admin_dict(admin),
    }


def _load_admin(request: Request, db: Session) -> tuple[PlatformAdmin, str]:
    scheme, _, token = request.headers.get("authorization", "").partition(" ")
    if scheme.lower() != "bearer" or not token:
        raise ApiError(401, "Sign in to continue.", "not_authenticated", {"WWW-Authenticate": "Bearer"})
    try:
        claims = security.decode_token(token, "platform")
    except security.AuthNotConfigured:
        raise ApiError(503, "Sign-in is not available yet.", "auth_not_configured") from None
    if claims is None:
        raise ApiError(
            401,
            "Your session has ended. Please sign in again.",
            "invalid_token",
            {"WWW-Authenticate": "Bearer"},
        )
    admin = db.get(PlatformAdmin, claims["sub"])
    if admin is None or admin.status != "active":
        raise ApiError(401, "Your session has ended. Please sign in again.", "invalid_token")
    return admin, claims.get("scp", "")


def admin_any_scope(request: Request, db: Session = Depends(get_platform_db)) -> PlatformAdmin:
    """Signed in, possibly still completing first-time setup."""
    return _load_admin(request, db)[0]


def admin_full(request: Request, db: Session = Depends(get_platform_db)) -> PlatformAdmin:
    """Signed in with a full token, issued only after password change AND two-step verification.

    The current state is re-checked on every request, so clearing an administrator's two-step
    verification or forcing a password change takes effect immediately.
    """
    admin, scope = _load_admin(request, db)
    if scope != "full":
        raise ApiError(403, "Finish account setup first.", "setup_required")
    if _scope(admin) != "full":
        raise ApiError(401, "Your session has ended. Please sign in again.", "invalid_token")
    return admin


def _record_failure(db: Session, admin: PlatformAdmin) -> None:
    admin.failed_login_count += 1
    if admin.failed_login_count >= settings.login_max_failures:
        admin.locked_until = _now() + timedelta(minutes=settings.login_lockout_minutes)
        admin.failed_login_count = 0
        logger.warning("platform admin locked admin=%s", admin.id)
    db.commit()


def _throttle(request: Request, prefix: str) -> None:
    ip = request.client.host if request.client else "unknown"
    if not platform_limiter.allow(
        f"{prefix}:{ip}", settings.login_ip_limit, settings.login_ip_window_seconds
    ):
        raise ApiError(
            429,
            "Too many attempts. Please try again later.",
            "rate_limited",
            {"Retry-After": str(settings.login_ip_window_seconds)},
        )


# ---- authentication --------------------------------------------------------------------------
@router.post("/auth/login")
def login(payload: LoginIn, request: Request, db: Session = Depends(get_platform_db)) -> dict:
    _require_configured()
    _throttle(request, "login")
    admin = db.scalar(select(PlatformAdmin).where(PlatformAdmin.email == payload.email.lower()))
    locked = admin is not None and admin.locked_until is not None and _aware(admin.locked_until) > _now()
    password_ok = security.verify_password(payload.password, admin.password_hash if admin else None)
    if admin is None or locked or not password_ok:
        if admin is not None and not locked and not password_ok and admin.status == "active":
            _record_failure(db, admin)
        raise ApiError(401, _GENERIC, "invalid_credentials")
    if admin.status != "active":
        raise ApiError(403, "This account is not active.", "account_inactive")
    admin.failed_login_count = 0
    admin.locked_until = None
    if admin.mfa_enabled:
        db.commit()
        return {"mfa_required": True, "mfa_token": security.create_platform_mfa_token(admin.id)}
    admin.last_login_at = _now()
    audit.record(
        db,
        tenant_id=None,
        actor_user_id=admin.id,
        action="platform.login",
        entity_type="platform_admin",
        entity_id=admin.id,
        after={"mfa": False},
    )
    result = _token_response(admin)
    db.commit()
    return result


@router.post("/auth/mfa/verify")
def mfa_verify(payload: MfaVerifyIn, request: Request, db: Session = Depends(get_platform_db)) -> dict:
    _require_configured()
    _throttle(request, "mfa")
    claims = security.decode_token(payload.mfa_token, "platform_mfa")
    if claims is None:
        raise ApiError(401, "Your sign-in expired. Please start again.", "invalid_token")
    admin = db.get(PlatformAdmin, claims["sub"])
    if admin is None or admin.status != "active" or not admin.mfa_enabled or not admin.mfa_secret_enc:
        raise ApiError(401, "Invalid code.", "invalid_code")
    if admin.locked_until is not None and _aware(admin.locked_until) > _now():
        raise ApiError(401, "Invalid code.", "invalid_code")
    secret = security.decrypt_secret(admin.mfa_secret_enc)
    step = security.verify_totp(secret, payload.code, admin.mfa_last_step) if secret else None
    if step is None:
        _record_failure(db, admin)
        raise ApiError(401, "Invalid code.", "invalid_code")
    admin.mfa_last_step = step
    admin.failed_login_count = 0
    admin.last_login_at = _now()
    audit.record(
        db,
        tenant_id=None,
        actor_user_id=admin.id,
        action="platform.login",
        entity_type="platform_admin",
        entity_id=admin.id,
        after={"mfa": True},
    )
    result = _token_response(admin)
    db.commit()
    return result


@router.get("/auth/me")
def me(request: Request, db: Session = Depends(get_platform_db)) -> dict:
    admin, scope = _load_admin(request, db)
    return {"admin": _admin_dict(admin), "scope": scope}


@router.post("/auth/change-password")
def change_password(
    payload: ChangePasswordIn,
    admin: PlatformAdmin = Depends(admin_any_scope),
    db: Session = Depends(get_platform_db),
) -> dict:
    if not security.verify_password(payload.current_password, admin.password_hash):
        raise ApiError(400, "Your current password is incorrect.", "wrong_password")
    problem = security.password_problem(payload.new_password, admin.email, strict=True)
    if problem:
        raise ApiError(422, problem, "weak_password")
    if payload.new_password == payload.current_password:
        raise ApiError(422, "Choose a password different from the current one.", "weak_password")
    admin.password_hash = security.hash_password(payload.new_password)
    admin.must_change_password = False
    audit.record(
        db,
        tenant_id=None,
        actor_user_id=admin.id,
        action="platform.password_changed",
        entity_type="platform_admin",
        entity_id=admin.id,
    )
    result = _token_response(admin)
    db.commit()
    return result


@router.post("/auth/mfa/setup")
def mfa_setup(
    admin: PlatformAdmin = Depends(admin_any_scope), db: Session = Depends(get_platform_db)
) -> dict:
    if admin.mfa_enabled:
        raise ApiError(409, "Two-step verification is already on.", "mfa_already_enabled")
    secret = security.new_totp_secret()
    admin.mfa_secret_enc = security.encrypt_secret(secret)
    admin.mfa_last_step = None
    db.commit()
    return {"secret": secret, "otpauth_uri": security.totp_uri(secret, admin.email)}


@router.post("/auth/mfa/enable")
def mfa_enable(
    payload: MfaCodeIn,
    admin: PlatformAdmin = Depends(admin_any_scope),
    db: Session = Depends(get_platform_db),
) -> dict:
    secret = security.decrypt_secret(admin.mfa_secret_enc) if admin.mfa_secret_enc else None
    if admin.mfa_enabled or secret is None:
        raise ApiError(409, "Start setup first.", "mfa_not_pending")
    step = security.verify_totp(secret, payload.code, None)
    if step is None:
        raise ApiError(
            400, "That code is not correct. Check your authenticator app and try again.", "invalid_code"
        )
    admin.mfa_enabled = True
    admin.mfa_last_step = step
    audit.record(
        db,
        tenant_id=None,
        actor_user_id=admin.id,
        action="platform.mfa_enabled",
        entity_type="platform_admin",
        entity_id=admin.id,
    )
    db.commit()
    # No full token is issued here: signing in again proves the second factor works.
    return {"mfa_enabled": True, "reauth_required": True}


# ---- businesses ------------------------------------------------------------------------------
def _user_row(user: User, membership: Membership) -> dict:
    return {
        "id": user.id,
        "email": user.email,
        "name": user.name,
        "role": membership.role,
        "phone": user.phone_e164,
        "invite_pending": user.invite_token_hash is not None,
        "status": user.status,
        "mfa_enabled": user.mfa_enabled,
        "must_change_password": user.must_change_password,
        "last_login_at": user.last_login_at.isoformat() if user.last_login_at else None,
    }


def _summaries(db: Session, tenants: list[Tenant]) -> list[dict]:
    ids = [t.id for t in tenants]
    services: dict[str, list[str]] = {i: [] for i in ids}
    for tenant_id, key in db.execute(
        select(TenantService.tenant_id, TenantService.service_key).where(TenantService.tenant_id.in_(ids))
    ):
        services[tenant_id].append(key)
    owners = dict.fromkeys(ids, 0)
    users = dict.fromkeys(ids, 0)
    for tenant_id, role, count in db.execute(
        select(Membership.tenant_id, Membership.role, func.count())
        .where(Membership.tenant_id.in_(ids))
        .group_by(Membership.tenant_id, Membership.role)
    ):
        users[tenant_id] += count
        if role == "owner":
            owners[tenant_id] += count
    return [
        {
            "id": t.id,
            "name": t.name,
            "slug": t.slug,
            "status": t.status,
            "created_at": t.created_at.isoformat(),
            "services": sorted(services[t.id]),
            "plan": t.plan,
            "billing_mode": t.billing_mode,
            "restriction": t.restriction(),
            "trial_ends_at": t.trial_ends_at.isoformat() if t.trial_ends_at else None,
            "owner_count": owners[t.id],
            "user_count": users[t.id],
        }
        for t in tenants
    ]


def _tenant(db: Session, tenant_id: str) -> Tenant:
    tenant = db.get(Tenant, tenant_id)
    if tenant is None:
        raise ApiError(404, "Business not found.", "not_found")
    return tenant


def _detail(db: Session, tenant: Tenant) -> dict:
    rows = db.execute(
        select(User, Membership)
        .join(Membership, Membership.user_id == User.id)
        .where(Membership.tenant_id == tenant.id)
        .order_by(Membership.created_at)
    ).all()
    return {
        "id": tenant.id,
        "name": tenant.name,
        "slug": tenant.slug,
        "status": tenant.status,
        "currency": tenant.currency,
        "default_language": tenant.default_language,
        "contact_phone": tenant.contact_phone,
        "contact_email": tenant.contact_email,
        "created_at": tenant.created_at.isoformat(),
        "plan": tenant.plan,
        "billing_mode": tenant.billing_mode,
        "payment_reference": tenant.payment_reference,
        "payment_confirmed_at": tenant.payment_confirmed_at.isoformat()
        if tenant.payment_confirmed_at
        else None,
        "trial_ends_at": tenant.trial_ends_at.isoformat() if tenant.trial_ends_at else None,
        "approved_at": tenant.approved_at.isoformat() if tenant.approved_at else None,
        "rejected_reason": tenant.rejected_reason,
        "restriction": tenant.restriction(),
        "services": platform_ops.service_keys(db, tenant.id),
        "users": [_user_row(u, m) for u, m in rows],
    }


def _member(db: Session, tenant: Tenant, user_id: str) -> tuple[User, Membership]:
    row = db.execute(
        select(User, Membership)
        .join(Membership, Membership.user_id == User.id)
        .where(Membership.tenant_id == tenant.id, User.id == user_id)
    ).first()
    if row is None:
        raise ApiError(404, "User not found in this business.", "not_found")
    return row[0], row[1]


def _alert(
    background: BackgroundTasks, admin: PlatformAdmin, what: str, tenant: Tenant, who: str = ""
) -> None:
    """Email the platform owner about a sensitive action. Never contains a password."""
    text = f"{admin.email} {what} for '{tenant.name}' ({tenant.slug}){' - ' + who if who else ''}."
    background.add_task(notifications.send_platform_alert, f"JasiriHub platform action: {what}", text)


def _deliver_invite(user: User, tenant: Tenant, token: str | None) -> dict:
    """Email the one-time link when email is set up, and always return it so it can be shared another way.

    The link is shown once to the platform administrator and is not stored (only its hash is).
    """
    if token is None:
        return {}
    link = f"{settings.dashboard_url.rstrip('/')}/#/invite/{token}"
    hours = security.INVITE_TTL_HOURS
    status = notifications.send_owner_invite(user.email, user.name, tenant.name, link, hours)
    return {
        "url": link,
        "expires_at": user.invite_expires_at.isoformat() if user.invite_expires_at else None,
        "email_status": status,
        "message": (
            f"Hello {user.name}, your JasiriHub account for {tenant.name} is ready. "
            f"Open this link to choose your password (works once, expires in {hours} hours): {link}"
        ),
    }


@router.get("/services")
def list_services(_: PlatformAdmin = Depends(admin_full)) -> list[dict]:
    return [
        {"key": s.key, "label": s.label, "description": s.description, "available": s.available}
        for s in SERVICES.values()
    ]


@router.get("/tenants")
def list_tenants(
    q: str | None = Query(None, max_length=60),
    status: str | None = Query(None, pattern="^(pending|active|suspended|rejected)$"),
    _: PlatformAdmin = Depends(admin_full),
    db: Session = Depends(get_platform_db),
) -> dict:
    query = select(Tenant).order_by(Tenant.created_at.desc()).limit(200)
    if status:
        query = query.where(Tenant.status == status)
    if q and q.strip():
        like = "%" + q.strip().replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
        query = query.where(Tenant.name.ilike(like, escape="\\") | Tenant.slug.ilike(like, escape="\\"))
    return {"items": _summaries(db, list(db.scalars(query)))}


@router.post("/tenants", status_code=201)
def create_tenant(
    payload: TenantCreateIn,
    background: BackgroundTasks,
    admin: PlatformAdmin = Depends(admin_full),
    db: Session = Depends(get_platform_db),
) -> dict:
    with _problems():
        platform_ops.normalise_email(payload.owner_email)  # fail before anything is written
        tenant = platform_ops.create_tenant(
            db,
            payload.name,
            payload.slug,
            payload.services,
            admin.id,
            contact_phone=payload.contact_phone,
            contact_email=payload.contact_email,
        )
        user, _, token = platform_ops.create_owner(
            db, tenant, payload.owner_email, payload.owner_name, admin.id, phone=payload.owner_phone
        )
    db.commit()
    _alert(background, admin, "created a business", tenant, f"owner {user.email}")
    return {
        "tenant": _summaries(db, [tenant])[0],
        "owner": {"id": user.id, "email": user.email, "name": user.name, "phone": user.phone_e164},
        "invite": _deliver_invite(user, tenant, token),
    }


@router.get("/tenants/{tenant_id}")
def tenant_detail(
    tenant_id: str, _: PlatformAdmin = Depends(admin_full), db: Session = Depends(get_platform_db)
) -> dict:
    return _detail(db, _tenant(db, tenant_id))


@router.put("/tenants/{tenant_id}/services")
def set_services(
    tenant_id: str,
    payload: ServicesIn,
    admin: PlatformAdmin = Depends(admin_full),
    db: Session = Depends(get_platform_db),
) -> dict:
    tenant = _tenant(db, tenant_id)
    with _problems():
        platform_ops.set_exact_services(db, tenant, payload.services, admin.id)
    db.commit()
    return _detail(db, tenant)


@router.post("/tenants/{tenant_id}/status")
def set_status(
    tenant_id: str,
    payload: StatusIn,
    background: BackgroundTasks,
    admin: PlatformAdmin = Depends(admin_full),
    db: Session = Depends(get_platform_db),
) -> dict:
    tenant = _tenant(db, tenant_id)
    with _problems():
        platform_ops.set_tenant_status(db, tenant, payload.status, admin.id)
    db.commit()
    _alert(background, admin, f"set status to {payload.status}", tenant)
    return _detail(db, tenant)


@router.post("/tenants/{tenant_id}/approve")
def approve_business(
    tenant_id: str,
    background: BackgroundTasks,
    admin: PlatformAdmin = Depends(admin_full),
    db: Session = Depends(get_platform_db),
) -> dict:
    """Approve a self-signed-up business: switch on its plan's services and start its trial or paid time."""
    tenant = _tenant(db, tenant_id)
    with _problems():
        services = platform_ops.approve_business(db, tenant, admin.id)
    db.commit()
    _alert(background, admin, "approved a business", tenant, "services: " + ", ".join(services))
    return _detail(db, tenant)


@router.post("/tenants/{tenant_id}/reject")
def reject_business(
    tenant_id: str,
    payload: RejectIn,
    background: BackgroundTasks,
    admin: PlatformAdmin = Depends(admin_full),
    db: Session = Depends(get_platform_db),
) -> dict:
    tenant = _tenant(db, tenant_id)
    with _problems():
        platform_ops.reject_business(db, tenant, payload.reason, admin.id)
    db.commit()
    _alert(background, admin, "rejected a business", tenant)
    return _detail(db, tenant)


@router.post("/tenants/{tenant_id}/confirm-payment")
def confirm_payment(
    tenant_id: str,
    payload: PaymentIn,
    background: BackgroundTasks,
    admin: PlatformAdmin = Depends(admin_full),
    db: Session = Depends(get_platform_db),
) -> dict:
    """A trial business has paid: lift the trial limit (also re-opens an expired trial)."""
    tenant = _tenant(db, tenant_id)
    with _problems():
        platform_ops.confirm_payment(db, tenant, payload.payment_reference, admin.id)
    db.commit()
    _alert(background, admin, "confirmed a payment", tenant)
    return _detail(db, tenant)


@router.post("/tenants/{tenant_id}/owners", status_code=201)
def add_owner(
    tenant_id: str,
    payload: OwnerIn,
    background: BackgroundTasks,
    admin: PlatformAdmin = Depends(admin_full),
    db: Session = Depends(get_platform_db),
) -> dict:
    tenant = _tenant(db, tenant_id)
    with _problems():
        user, _, token = platform_ops.create_owner(
            db, tenant, payload.email, payload.name, admin.id, phone=payload.phone
        )
    db.commit()
    _alert(background, admin, "added an owner", tenant, user.email)
    return {"user": _user_row(user, Membership(role="owner")), "invite": _deliver_invite(user, tenant, token)}


@router.post("/tenants/{tenant_id}/users/{user_id}/invite")
def resend_invite(
    tenant_id: str,
    user_id: str,
    background: BackgroundTasks,
    admin: PlatformAdmin = Depends(admin_full),
    db: Session = Depends(get_platform_db),
) -> dict:
    """Issue a fresh link for someone who has not signed in yet. The earlier link stops working."""
    tenant = _tenant(db, tenant_id)
    user, _ = _member(db, tenant, user_id)
    if user.last_login_at is not None:
        raise ApiError(
            409, "This person has already signed in. Use Reset password instead.", "already_active"
        )
    token = platform_ops.issue_invite(user)
    audit.record(
        db,
        tenant_id=tenant.id,
        actor_user_id=admin.id,
        action="platform.resend_invite",
        entity_type="user",
        entity_id=user.id,
        after={"email": user.email},
    )
    db.commit()
    _alert(background, admin, "re-sent an invitation", tenant, user.email)
    return {"invite": _deliver_invite(user, tenant, token)}


@router.post("/tenants/{tenant_id}/users/{user_id}/reset-password")
def reset_password(
    tenant_id: str,
    user_id: str,
    background: BackgroundTasks,
    admin: PlatformAdmin = Depends(admin_full),
    db: Session = Depends(get_platform_db),
) -> dict:
    tenant = _tenant(db, tenant_id)
    user, _ = _member(db, tenant, user_id)
    temp = platform_ops.reset_password(db, tenant, user, admin.id)
    db.commit()
    _alert(background, admin, "reset a user's password", tenant, user.email)
    return {"temporary_password": temp}


@router.post("/tenants/{tenant_id}/users/{user_id}/reset-mfa")
def reset_mfa(
    tenant_id: str,
    user_id: str,
    background: BackgroundTasks,
    admin: PlatformAdmin = Depends(admin_full),
    db: Session = Depends(get_platform_db),
) -> dict:
    tenant = _tenant(db, tenant_id)
    user, _ = _member(db, tenant, user_id)
    platform_ops.reset_mfa(db, tenant, user, admin.id)
    db.commit()
    _alert(background, admin, "reset a user's two-step verification", tenant, user.email)
    return {"mfa_enabled": False}


@router.post("/tenants/{tenant_id}/users/{user_id}/status")
def set_user_status(
    tenant_id: str,
    user_id: str,
    payload: StatusIn,
    admin: PlatformAdmin = Depends(admin_full),
    db: Session = Depends(get_platform_db),
) -> dict:
    tenant = _tenant(db, tenant_id)
    user, membership = _member(db, tenant, user_id)
    with _problems():
        platform_ops.set_user_status(db, tenant, user, payload.status, admin.id)
    db.commit()
    return _user_row(user, membership)


@router.get("/audit")
def platform_audit(
    tenant_id: str | None = Query(None, max_length=36),
    limit: int = Query(100, ge=1, le=200),
    _: PlatformAdmin = Depends(admin_full),
    db: Session = Depends(get_platform_db),
) -> dict:
    query = (
        select(AuditLog, Tenant.name)
        .outerjoin(Tenant, Tenant.id == AuditLog.tenant_id)
        .where(AuditLog.action.like("platform.%"))
        .order_by(AuditLog.created_at.desc(), AuditLog.id.desc())
        .limit(limit)
    )
    if tenant_id:
        query = query.where(AuditLog.tenant_id == tenant_id)
    rows = db.execute(query).all()
    actor_ids = {r.actor_user_id for r, _ in rows if r.actor_user_id}
    actors = {
        row[0]: row[1]
        for row in db.execute(
            select(PlatformAdmin.id, PlatformAdmin.email).where(PlatformAdmin.id.in_(actor_ids or {"-"}))
        )
    }
    return {
        "items": [
            {
                "id": r.id,
                "created_at": r.created_at.isoformat(),
                "tenant_id": r.tenant_id,
                "tenant_name": name,
                "action": r.action,
                "entity_type": r.entity_type,
                "entity_id": r.entity_id,
                "actor": actors.get(r.actor_user_id, "command line" if not r.actor_user_id else "unknown"),
                "after": r.after,
            }
            for r, name in rows
        ]
    }
