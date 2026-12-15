"""Platform-administrator operations, shared by the CLI and the web console.

These are the only code paths that create businesses and owners or change service entitlements. They
raise PlatformError with a message safe to show the administrator; callers turn it into a CLI exit or an
API problem response. Audit rows are written in the caller's transaction.
"""

import re
from datetime import timedelta

from email_validator import EmailNotValidError, validate_email
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app import audit, security
from app.models import Membership, RefreshSession, Tenant, TenantService, User
from app.models._common import utcnow
from app.service_catalog import SERVICES

SLUG_RE = re.compile(r"^[a-z0-9][a-z0-9-]{1,58}[a-z0-9]$")


class PlatformError(Exception):
    def __init__(self, message: str, code: str = "invalid_request", status: int = 422):
        super().__init__(message)
        self.message, self.code, self.status = message, code, status


def check_services(keys: list[str]) -> list[str]:
    unknown = [k for k in keys if k not in SERVICES]
    if unknown:
        raise PlatformError(
            f"Unknown service(s): {', '.join(unknown)}. Valid: {', '.join(SERVICES)}", "unknown_service"
        )
    return list(dict.fromkeys(keys))  # de-duplicated, order kept


def service_keys(db: Session, tenant_id: str) -> list[str]:
    return sorted(db.scalars(select(TenantService.service_key).where(TenantService.tenant_id == tenant_id)))


def grant(db: Session, tenant: Tenant, keys: list[str]) -> None:
    have = set(service_keys(db, tenant.id))
    for key in keys:
        if key not in have:
            db.add(TenantService(tenant_id=tenant.id, service_key=key))


def set_exact_services(db: Session, tenant: Tenant, keys: list[str], actor: str | None) -> dict:
    keys = check_services(keys)
    before = service_keys(db, tenant.id)
    for row in db.scalars(select(TenantService).where(TenantService.tenant_id == tenant.id)):
        if row.service_key not in keys:
            db.delete(row)
    grant(db, tenant, keys)
    after = sorted(keys)
    audit.record(
        db,
        tenant_id=tenant.id,
        actor_user_id=actor,
        action="platform.set_services",
        entity_type="tenant",
        entity_id=tenant.id,
        before={"services": before},
        after={"services": after},
    )
    return {"before": before, "after": after}


def normalise_email(email: str) -> str:
    try:
        return validate_email(email, check_deliverability=False).normalized.lower()
    except EmailNotValidError as exc:
        raise PlatformError(f"Invalid email address: {exc}", "invalid_email") from None


def normalise_phone(phone: str | None) -> str | None:
    """International format only (country code included): '+254712345678'. Empty means not given."""
    if phone is None or not phone.strip():
        return None
    digits = re.sub(r"[\s\-().]", "", phone.strip())
    if digits.startswith("00"):
        digits = "+" + digits[2:]
    if not re.fullmatch(r"\+?[1-9]\d{7,14}", digits):
        raise PlatformError(
            "Enter the phone number with its country code, for example +254712345678.", "invalid_phone"
        )
    return digits if digits.startswith("+") else "+" + digits


def create_tenant(
    db: Session,
    name: str,
    slug: str,
    services: list[str],
    actor: str | None = None,
    contact_phone: str | None = None,
    contact_email: str | None = None,
) -> Tenant:
    name = " ".join(name.split())
    if not name:
        raise PlatformError("Business name is required.", "invalid_name")
    if not SLUG_RE.match(slug):
        raise PlatformError("Slug must be 3-60 chars: lowercase letters, digits and hyphens.", "invalid_slug")
    services = check_services(services)
    if db.scalar(select(Tenant.id).where(Tenant.slug == slug)):
        raise PlatformError(f"Slug '{slug}' is already taken.", "slug_taken", 409)
    tenant = Tenant(
        name=name,
        slug=slug,
        contact_phone=normalise_phone(contact_phone),
        contact_email=normalise_email(contact_email) if contact_email and contact_email.strip() else None,
    )
    db.add(tenant)
    db.flush()
    grant(db, tenant, services)
    audit.record(
        db,
        tenant_id=tenant.id,
        actor_user_id=actor,
        action="platform.create_tenant",
        entity_type="tenant",
        entity_id=tenant.id,
        after={"slug": slug, "services": services},
    )
    return tenant


def issue_invite(user: User) -> str:
    """Create a fresh single-use invitation link token (replacing any earlier one) and return it once."""
    token, token_hash = security.new_invite_token()
    user.invite_token_hash = token_hash
    user.invite_expires_at = utcnow() + timedelta(hours=security.INVITE_TTL_HOURS)
    return token


def create_owner(
    db: Session,
    tenant: Tenant,
    email: str,
    name: str,
    actor: str | None = None,
    phone: str | None = None,
    invite: bool = True,
) -> tuple[User, str | None, str | None]:
    """Returns (user, temporary_password, invite_token). With `invite` the owner chooses their own password
    through a one-time link and no password exists to send; the command line keeps temporary passwords."""
    email = normalise_email(email)
    phone = normalise_phone(phone)
    name = " ".join(name.split())
    if not name:
        raise PlatformError("Owner name is required.", "invalid_name")
    if db.scalar(select(User.id).where(User.email == email)):
        raise PlatformError("A user with that email already exists.", "email_taken", 409)
    temp = security.temporary_password()  # with an invite it is discarded: nobody ever sees it
    user = User(
        email=email,
        name=name,
        phone_e164=phone,
        password_hash=security.hash_password(temp),
        must_change_password=True,
    )
    token = issue_invite(user) if invite else None
    db.add(user)
    db.flush()
    db.add(Membership(tenant_id=tenant.id, user_id=user.id, role="owner"))
    audit.record(
        db,
        tenant_id=tenant.id,
        actor_user_id=actor,
        action="platform.create_owner",
        entity_type="user",
        entity_id=user.id,
        after={"email": email, "invite": invite},
    )
    return user, (None if invite else temp), token


def revoke_sessions(db: Session, user_ids: list[str]) -> None:
    if user_ids:
        db.execute(
            update(RefreshSession)
            .where(RefreshSession.user_id.in_(user_ids), RefreshSession.revoked_at.is_(None))
            .values(revoked_at=utcnow())
        )


def set_tenant_status(db: Session, tenant: Tenant, status: str, actor: str | None) -> None:
    if status not in ("active", "suspended"):
        raise PlatformError("Status must be active or suspended.", "invalid_status")
    before = tenant.status
    tenant.status = status
    if status == "suspended":  # sign everyone out of this business right away
        revoke_sessions(
            db, list(db.scalars(select(Membership.user_id).where(Membership.tenant_id == tenant.id)))
        )
    audit.record(
        db,
        tenant_id=tenant.id,
        actor_user_id=actor,
        action="platform.set_tenant_status",
        entity_type="tenant",
        entity_id=tenant.id,
        before={"status": before},
        after={"status": status},
    )


def reset_password(db: Session, tenant: Tenant, user: User, actor: str | None) -> str:
    temp = security.temporary_password()
    user.password_hash = security.hash_password(temp)
    user.must_change_password = True
    user.failed_login_count = 0
    user.locked_until = None
    revoke_sessions(db, [user.id])
    audit.record(
        db,
        tenant_id=tenant.id,
        actor_user_id=actor,
        action="platform.reset_password",
        entity_type="user",
        entity_id=user.id,
        after={"email": user.email},
    )
    return temp


def reset_mfa(db: Session, tenant: Tenant, user: User, actor: str | None) -> None:
    user.mfa_enabled = False
    user.mfa_secret_enc = None
    user.mfa_last_step = None
    revoke_sessions(db, [user.id])
    audit.record(
        db,
        tenant_id=tenant.id,
        actor_user_id=actor,
        action="platform.reset_mfa",
        entity_type="user",
        entity_id=user.id,
        after={"email": user.email},
    )


def set_user_status(db: Session, tenant: Tenant, user: User, status: str, actor: str | None) -> None:
    if status not in ("active", "disabled"):
        raise PlatformError("Status must be active or disabled.", "invalid_status")
    before = user.status
    user.status = status
    if status == "disabled":
        revoke_sessions(db, [user.id])
    audit.record(
        db,
        tenant_id=tenant.id,
        actor_user_id=actor,
        action="platform.set_user_status",
        entity_type="user",
        entity_id=user.id,
        before={"status": before},
        after={"status": status, "email": user.email},
    )
