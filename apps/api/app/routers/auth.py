import logging
import uuid
from datetime import UTC, datetime, timedelta

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, ConfigDict, EmailStr, Field
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app import audit, security
from app.config import settings
from app.db import get_db, set_tenant_context
from app.deps import AuthContext, current_context
from app.errors import ApiError
from app.models import Membership, RefreshSession, Tenant, TenantService, User
from app.ratelimit import SlidingWindowLimiter
from app.service_catalog import SERVICES

logger = logging.getLogger("jasirihub.auth")
router = APIRouter(prefix="/api/v1/auth", tags=["auth"])
login_limiter = SlidingWindowLimiter()

_GENERIC = "Invalid email or password."


# ---- schemas ---------------------------------------------------------------------------------
class LoginIn(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    email: EmailStr
    password: str = Field(min_length=1, max_length=200)


class RefreshIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    refresh_token: str = Field(min_length=20, max_length=200)


class ChangePasswordIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    current_password: str = Field(min_length=1, max_length=200)
    new_password: str = Field(min_length=1, max_length=200)


class MfaCodeIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    code: str = Field(min_length=6, max_length=10)


class MfaVerifyIn(MfaCodeIn):
    mfa_token: str = Field(min_length=20, max_length=2000)


class MfaDisableIn(MfaCodeIn):
    password: str = Field(min_length=1, max_length=200)


# ---- helpers ---------------------------------------------------------------------------------
def _require_configured() -> None:
    if not security.auth_configured():
        raise ApiError(503, "Sign-in is not available yet.", "auth_not_configured")


def _now() -> datetime:
    return datetime.now(UTC)


def _aware(value: datetime) -> datetime:
    return value if value.tzinfo else value.replace(tzinfo=UTC)


def _services_for(db: Session, tenant_id: str) -> list[dict]:
    keys = set(db.scalars(select(TenantService.service_key).where(TenantService.tenant_id == tenant_id)))
    return [
        {"key": s.key, "label": s.label, "description": s.description, "available": s.available}
        for s in SERVICES.values()
        if s.key in keys
    ]


def subscription_state(tenant: Tenant) -> dict:
    """What the dashboard needs to show a waiting or expired business. No payment details beyond 'on file'."""
    return {
        "status": tenant.status,
        "restriction": tenant.restriction(),
        "plan": tenant.plan,
        "billing_mode": tenant.billing_mode,
        "payment_reference_on_file": bool(tenant.payment_reference),
        "payment_confirmed": tenant.payment_confirmed_at is not None,
        "trial_ends_at": tenant.trial_ends_at.isoformat() if tenant.trial_ends_at else None,
        "rejected_reason": tenant.rejected_reason,
    }


def _profile(db: Session, user: User, tenant: Tenant, role: str) -> dict:
    return {
        "user": {"id": user.id, "email": user.email, "name": user.name, "mfa_enabled": user.mfa_enabled},
        "tenant": {
            "id": tenant.id,
            "name": tenant.name,
            "slug": tenant.slug,
            "currency": tenant.currency,
            "default_language": tenant.default_language,
        },
        "role": role,
        "must_change_password": user.must_change_password,
        "services": _services_for(db, tenant.id),
        "subscription": subscription_state(tenant),
    }


def _issue_tokens(
    db: Session, request: Request, user: User, tenant: Tenant, role: str, family_id: str | None = None
) -> dict:
    access, ttl = security.create_access_token(user.id, tenant.id, role, user.must_change_password)
    refresh, refresh_hash = security.new_refresh_token()
    db.add(
        RefreshSession(
            user_id=user.id,
            tenant_id=tenant.id,
            family_id=family_id or str(uuid.uuid4()),
            token_hash=refresh_hash,
            expires_at=_now() + timedelta(days=settings.refresh_token_days),
            user_agent=(request.headers.get("user-agent") or "")[:200] or None,
        )
    )
    return {
        "access_token": access,
        "refresh_token": refresh,
        "token_type": "Bearer",
        "expires_in": ttl,
        **_profile(db, user, tenant, role),
    }


def _revoke_family(db: Session, family_id: str) -> None:
    db.execute(
        update(RefreshSession)
        .where(RefreshSession.family_id == family_id, RefreshSession.revoked_at.is_(None))
        .values(revoked_at=_now())
    )


def _revoke_user_sessions(db: Session, user_id: str, except_family: str | None = None) -> None:
    stmt = update(RefreshSession).where(
        RefreshSession.user_id == user_id, RefreshSession.revoked_at.is_(None)
    )
    if except_family:
        stmt = stmt.where(RefreshSession.family_id != except_family)
    db.execute(stmt.values(revoked_at=_now()))


def _first_membership(db: Session, user: User) -> tuple[Tenant, Membership] | None:
    row = db.execute(
        select(Tenant, Membership)
        .join(Membership, Membership.tenant_id == Tenant.id)
        .where(
            Membership.user_id == user.id,
            Membership.status == "active",
            Tenant.status.in_(("active", "pending")),
        )
        .order_by(Membership.created_at)
    ).first()
    return (row[0], row[1]) if row else None


def _client_ip(request: Request) -> str:
    return request.client.host if request.client else "unknown"


# ---- endpoints -------------------------------------------------------------------------------
@router.post("/login")
def login(payload: LoginIn, request: Request, db: Session = Depends(get_db)) -> dict:
    _require_configured()
    if not login_limiter.allow(
        _client_ip(request), settings.login_ip_limit, settings.login_ip_window_seconds
    ):
        raise ApiError(
            429,
            "Too many attempts. Please try again later.",
            "rate_limited",
            {"Retry-After": str(settings.login_ip_window_seconds)},
        )

    email = payload.email.lower()
    user = db.scalar(select(User).where(User.email == email))
    locked = user is not None and user.locked_until is not None and _aware(user.locked_until) > _now()
    password_ok = security.verify_password(payload.password, user.password_hash if user else None)

    if user is None or locked or not password_ok:
        if user is not None and not locked and not password_ok and user.status == "active":
            user.failed_login_count += 1
            if user.failed_login_count >= settings.login_max_failures:
                user.locked_until = _now() + timedelta(minutes=settings.login_lockout_minutes)
                user.failed_login_count = 0
                logger.warning("account locked user=%s", user.id)
            db.commit()
        raise ApiError(401, _GENERIC, "invalid_credentials")

    # Password verified: now say clearly when the account itself is switched off.
    if user.status != "active":
        raise ApiError(403, "This account is not active. Contact your business owner.", "account_inactive")

    found = _first_membership(db, user)
    if found is None:
        raise ApiError(403, "This account is not active. Contact your business owner.", "account_inactive")
    tenant, membership = found
    set_tenant_context(db, tenant.id)

    user.failed_login_count = 0
    user.locked_until = None

    if user.mfa_enabled:
        db.commit()
        return {"mfa_required": True, "mfa_token": security.create_mfa_token(user.id, tenant.id)}

    user.last_login_at = _now()
    audit.record(
        db,
        tenant_id=tenant.id,
        actor_user_id=user.id,
        action="auth.login",
        entity_type="user",
        entity_id=user.id,
    )
    result = _issue_tokens(db, request, user, tenant, membership.role)
    db.commit()
    return result


@router.post("/mfa/verify")
def mfa_verify(payload: MfaVerifyIn, request: Request, db: Session = Depends(get_db)) -> dict:
    _require_configured()
    if not login_limiter.allow(
        "mfa:" + _client_ip(request), settings.login_ip_limit, settings.login_ip_window_seconds
    ):
        raise ApiError(429, "Too many attempts. Please try again later.", "rate_limited")
    claims = security.decode_token(payload.mfa_token, "mfa")
    if claims is None:
        raise ApiError(401, "Your sign-in expired. Please start again.", "invalid_token")
    user = db.get(User, claims["sub"])
    found = _first_membership(db, user) if user and user.status == "active" else None
    if user is None or found is None or not user.mfa_enabled or not user.mfa_secret_enc:
        raise ApiError(401, "Invalid code.", "invalid_code")
    secret = security.decrypt_secret(user.mfa_secret_enc)
    step = security.verify_totp(secret, payload.code, user.mfa_last_step) if secret else None
    if step is None:
        user.failed_login_count += 1
        if user.failed_login_count >= settings.login_max_failures:
            user.locked_until = _now() + timedelta(minutes=settings.login_lockout_minutes)
            user.failed_login_count = 0
        db.commit()
        raise ApiError(401, "Invalid code.", "invalid_code")
    tenant, membership = found
    set_tenant_context(db, tenant.id)
    user.mfa_last_step = step
    user.failed_login_count = 0
    user.last_login_at = _now()
    audit.record(
        db,
        tenant_id=tenant.id,
        actor_user_id=user.id,
        action="auth.login_mfa",
        entity_type="user",
        entity_id=user.id,
    )
    result = _issue_tokens(db, request, user, tenant, membership.role)
    db.commit()
    return result


@router.post("/refresh")
def refresh(payload: RefreshIn, request: Request, db: Session = Depends(get_db)) -> dict:
    _require_configured()
    session = db.scalar(
        select(RefreshSession).where(RefreshSession.token_hash == security.hash_token(payload.refresh_token))
    )
    if session is None or session.revoked_at is not None or _aware(session.expires_at) <= _now():
        raise ApiError(401, "Please sign in again.", "invalid_token")
    if session.used_at is not None:
        # A rotated token was presented again. Within a few seconds it is a benign double-refresh;
        # later it suggests theft, so the whole family is revoked.
        if (_now() - _aware(session.used_at)).total_seconds() > 10:
            _revoke_family(db, session.family_id)
            db.commit()
        raise ApiError(401, "Please sign in again.", "invalid_token")

    user = db.get(User, session.user_id)
    tenant = db.get(Tenant, session.tenant_id)
    membership = db.scalar(
        select(Membership).where(
            Membership.user_id == session.user_id, Membership.tenant_id == session.tenant_id
        )
    )
    if (
        not (user and tenant and membership)
        or "active" != user.status
        or "active" != membership.status
        or tenant.status not in ("active", "pending")
    ):
        _revoke_family(db, session.family_id)
        db.commit()
        raise ApiError(401, "Please sign in again.", "invalid_token")

    set_tenant_context(db, tenant.id)
    session.used_at = _now()
    result = _issue_tokens(db, request, user, tenant, membership.role, family_id=session.family_id)
    db.commit()
    return result


@router.post("/logout", status_code=204)
def logout(payload: RefreshIn, db: Session = Depends(get_db)) -> None:
    session = db.scalar(
        select(RefreshSession).where(RefreshSession.token_hash == security.hash_token(payload.refresh_token))
    )
    if session is not None:
        _revoke_family(db, session.family_id)
        db.commit()


@router.get("/me")
def me(ctx: AuthContext = Depends(current_context), db: Session = Depends(get_db)) -> dict:
    return _profile(db, ctx.user, ctx.tenant, ctx.role)


@router.post("/change-password")
def change_password(
    payload: ChangePasswordIn,
    request: Request,
    ctx: AuthContext = Depends(current_context),
    db: Session = Depends(get_db),
) -> dict:
    user = ctx.user
    if not security.verify_password(payload.current_password, user.password_hash):
        raise ApiError(400, "Your current password is incorrect.", "wrong_password")
    problem = security.password_problem(payload.new_password, user.email)
    if problem:
        raise ApiError(422, problem, "weak_password")
    if payload.new_password == payload.current_password:
        raise ApiError(422, "Choose a password different from the current one.", "weak_password")
    user.password_hash = security.hash_password(payload.new_password)
    user.must_change_password = False
    _revoke_user_sessions(db, user.id)
    audit.record(
        db,
        tenant_id=ctx.tenant.id,
        actor_user_id=user.id,
        action="auth.password_changed",
        entity_type="user",
        entity_id=user.id,
    )
    result = _issue_tokens(db, request, user, ctx.tenant, ctx.role)
    db.commit()
    return result


class InviteAcceptIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    token: str = Field(min_length=20, max_length=200)
    new_password: str = Field(min_length=1, max_length=200)


_INVALID_INVITE = "This invitation link is not valid or has expired. Ask for a new one."


@router.post("/invite/accept", status_code=204)
def accept_invite(payload: InviteAcceptIn, request: Request, db: Session = Depends(get_db)) -> None:
    """Choose a first password from a one-time invitation link. The link stops working afterwards."""
    _require_configured()
    if not login_limiter.allow(
        _client_ip(request), settings.login_ip_limit, settings.login_ip_window_seconds
    ):
        raise ApiError(
            429,
            "Too many attempts. Please try again later.",
            "rate_limited",
            {"Retry-After": str(settings.login_ip_window_seconds)},
        )
    user = db.scalar(select(User).where(User.invite_token_hash == security.hash_invite_token(payload.token)))
    if (
        user is None
        or user.status != "active"
        or user.invite_expires_at is None
        or _aware(user.invite_expires_at) <= _now()
    ):
        raise ApiError(400, _INVALID_INVITE, "invalid_invite")
    membership = db.scalar(
        select(Membership).where(Membership.user_id == user.id, Membership.status == "active")
    )
    tenant = db.get(Tenant, membership.tenant_id) if membership else None
    if tenant is None or tenant.status != "active":
        raise ApiError(400, _INVALID_INVITE, "invalid_invite")
    problem = security.password_problem(payload.new_password, user.email)
    if problem:
        raise ApiError(422, problem, "weak_password")
    user.password_hash = security.hash_password(payload.new_password)
    user.must_change_password = False
    user.invite_token_hash = None  # single use
    user.invite_expires_at = None
    user.failed_login_count = 0
    user.locked_until = None
    _revoke_user_sessions(db, user.id)
    set_tenant_context(db, tenant.id)
    audit.record(
        db,
        tenant_id=tenant.id,
        actor_user_id=user.id,
        action="auth.invite_accepted",
        entity_type="user",
        entity_id=user.id,
    )
    db.commit()


# ---- MFA enrolment ---------------------------------------------------------------------------
@router.post("/mfa/setup")
def mfa_setup(ctx: AuthContext = Depends(current_context), db: Session = Depends(get_db)) -> dict:
    _require_configured()
    user = ctx.user
    if user.mfa_enabled:
        raise ApiError(409, "Two-step verification is already on.", "mfa_already_enabled")
    secret = security.new_totp_secret()
    user.mfa_secret_enc = security.encrypt_secret(secret)
    user.mfa_last_step = None
    db.commit()
    return {"secret": secret, "otpauth_uri": security.totp_uri(secret, user.email)}


@router.post("/mfa/enable")
def mfa_enable(
    payload: MfaCodeIn, ctx: AuthContext = Depends(current_context), db: Session = Depends(get_db)
) -> dict:
    user = ctx.user
    secret = security.decrypt_secret(user.mfa_secret_enc) if user.mfa_secret_enc else None
    if user.mfa_enabled or secret is None:
        raise ApiError(409, "Start setup first.", "mfa_not_pending")
    step = security.verify_totp(secret, payload.code, None)
    if step is None:
        raise ApiError(
            400, "That code is not correct. Check your authenticator app and try again.", "invalid_code"
        )
    user.mfa_enabled = True
    user.mfa_last_step = step
    audit.record(
        db,
        tenant_id=ctx.tenant.id,
        actor_user_id=user.id,
        action="auth.mfa_enabled",
        entity_type="user",
        entity_id=user.id,
    )
    db.commit()
    return {"mfa_enabled": True}


@router.post("/mfa/disable")
def mfa_disable(
    payload: MfaDisableIn, ctx: AuthContext = Depends(current_context), db: Session = Depends(get_db)
) -> dict:
    user = ctx.user
    secret = security.decrypt_secret(user.mfa_secret_enc) if user.mfa_secret_enc else None
    if not user.mfa_enabled or secret is None:
        raise ApiError(409, "Two-step verification is not on.", "mfa_not_enabled")
    if (
        not security.verify_password(payload.password, user.password_hash)
        or security.verify_totp(secret, payload.code, user.mfa_last_step) is None
    ):
        raise ApiError(400, "Password or code is incorrect.", "invalid_credentials")
    user.mfa_enabled = False
    user.mfa_secret_enc = None
    user.mfa_last_step = None
    audit.record(
        db,
        tenant_id=ctx.tenant.id,
        actor_user_id=user.id,
        action="auth.mfa_disabled",
        entity_type="user",
        entity_id=user.id,
    )
    db.commit()
    return {"mfa_enabled": False}
