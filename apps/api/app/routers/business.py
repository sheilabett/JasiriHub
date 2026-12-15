import re
from typing import Literal

from fastapi import APIRouter, BackgroundTasks, Depends, Query, Response
from pydantic import BaseModel, ConfigDict, EmailStr, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app import audit, security
from app.db import get_db
from app.deps import ANY_ROLE, OWNER, WRITERS, AuthContext, access, current_context
from app.errors import ApiError
from app.models import (
    AuditLog,
    DeliveryZone,
    FaqEntry,
    Membership,
    PaymentMethod,
    RefreshSession,
    StoreLocation,
    User,
)
from app.models.business import PAYMENT_TYPES
from app.notifications import send_platform_alert
from app.pagination import PageParams, paginate
from app.types import Money

router = APIRouter(prefix="/api/v1/business", tags=["business"])
Strict = ConfigDict(extra="forbid", str_strip_whitespace=True)


def _get(db: Session, model, ctx: AuthContext, row_id: str):
    row = db.scalar(select(model).where(model.id == row_id, model.tenant_id == ctx.tenant.id))
    if row is None:
        raise ApiError(404, "Not found.", "not_found")
    return row


# ---- profile ---------------------------------------------------------------------------------
class ProfileOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    name: str
    slug: str
    currency: str
    timezone: str
    default_language: str
    contact_phone: str | None
    contact_email: str | None
    address: str | None
    business_hours: str | None
    reservation_window_hours: int


class ProfilePatch(BaseModel):
    model_config = Strict
    name: str | None = Field(None, min_length=1, max_length=200)
    default_language: Literal["en", "sw"] | None = None
    contact_phone: str | None = Field(None, max_length=25)
    contact_email: EmailStr | None = None
    address: str | None = Field(None, max_length=500)
    business_hours: str | None = Field(None, max_length=2000)
    reservation_window_hours: int | None = Field(None, ge=1, le=168)


PROFILE_FIELDS = list(ProfilePatch.model_fields)


@router.get("/profile", response_model=ProfileOut)
def get_profile(ctx: AuthContext = Depends(access(ANY_ROLE))):
    return ctx.tenant


@router.patch("/profile", response_model=ProfileOut)
def patch_profile(
    body: ProfilePatch, ctx: AuthContext = Depends(access(OWNER)), db: Session = Depends(get_db)
):
    before = audit.snapshot(ctx.tenant, PROFILE_FIELDS)
    for key, value in body.model_dump(exclude_unset=True).items():
        setattr(ctx.tenant, key, value)
    audit.record(
        db,
        tenant_id=ctx.tenant.id,
        actor_user_id=ctx.user.id,
        action="profile.update",
        entity_type="tenant",
        entity_id=ctx.tenant.id,
        before=before,
        after=audit.snapshot(ctx.tenant, PROFILE_FIELDS),
    )
    db.commit()
    return ctx.tenant


# ---- users (role-based creation) --------------------------------------------------------------
# Platform admin (CLI) creates tenants and owners. An owner creates staff / read_only users.
# Staff and read_only users cannot create or manage users.
class UserCreate(BaseModel):
    model_config = Strict
    email: EmailStr
    name: str = Field(min_length=1, max_length=200)
    role: Literal["staff", "read_only"]


class UserPatch(BaseModel):
    model_config = Strict
    name: str | None = Field(None, min_length=1, max_length=200)
    role: Literal["staff", "read_only"] | None = None
    status: Literal["active", "disabled"] | None = None


def _user_out(user: User, membership: Membership) -> dict:
    return {
        "id": user.id,
        "email": user.email,
        "name": user.name,
        "role": membership.role,
        "status": membership.status if user.status == "active" else "disabled",
        "mfa_enabled": user.mfa_enabled,
        "must_change_password": user.must_change_password,
        "last_login_at": user.last_login_at,
    }


def _managed(db: Session, ctx: AuthContext, user_id: str) -> tuple[User, Membership]:
    row = db.execute(
        select(User, Membership)
        .join(Membership, Membership.user_id == User.id)
        .where(User.id == user_id, Membership.tenant_id == ctx.tenant.id)
    ).first()
    if row is None:
        raise ApiError(404, "Not found.", "not_found")
    user, membership = row
    if membership.role == "owner" or user.id == ctx.user.id:
        raise ApiError(403, "Owners are managed by JasiriHub support.", "forbidden")
    return user, membership


@router.get("/users")
def list_users(ctx: AuthContext = Depends(access(OWNER)), db: Session = Depends(get_db)) -> list[dict]:
    rows = db.execute(
        select(User, Membership)
        .join(Membership, Membership.user_id == User.id)
        .where(Membership.tenant_id == ctx.tenant.id)
        .order_by(User.name)
    ).all()
    return [_user_out(u, m) for u, m in rows]


@router.post("/users", status_code=201)
def create_user(
    body: UserCreate, ctx: AuthContext = Depends(access(OWNER)), db: Session = Depends(get_db)
) -> dict:
    email = body.email.lower()
    if db.scalar(select(User.id).where(User.email == email)):
        raise ApiError(409, "That email address cannot be used. Try a different one.", "email_unavailable")
    temp = security.temporary_password()
    user = User(
        email=email, name=body.name, password_hash=security.hash_password(temp), must_change_password=True
    )
    db.add(user)
    db.flush()
    membership = Membership(tenant_id=ctx.tenant.id, user_id=user.id, role=body.role)
    db.add(membership)
    audit.record(
        db,
        tenant_id=ctx.tenant.id,
        actor_user_id=ctx.user.id,
        action="user.create",
        entity_type="user",
        entity_id=user.id,
        after={"email": email, "role": body.role},
    )
    db.commit()
    return {**_user_out(user, membership), "temporary_password": temp}


@router.patch("/users/{user_id}")
def patch_user(
    user_id: str, body: UserPatch, ctx: AuthContext = Depends(access(OWNER)), db: Session = Depends(get_db)
) -> dict:
    user, membership = _managed(db, ctx, user_id)
    before = {"name": user.name, "role": membership.role, "status": membership.status}
    data = body.model_dump(exclude_unset=True)
    if "name" in data:
        user.name = data["name"]
    if "role" in data:
        membership.role = data["role"]
    if "status" in data:
        membership.status = data["status"]
        if data["status"] == "disabled":
            db.execute(
                RefreshSession.__table__.update()
                .where(
                    RefreshSession.user_id == user.id,
                    RefreshSession.tenant_id == ctx.tenant.id,
                    RefreshSession.revoked_at.is_(None),
                )
                .values(revoked_at=func.now())
            )
    audit.record(
        db,
        tenant_id=ctx.tenant.id,
        actor_user_id=ctx.user.id,
        action="user.update",
        entity_type="user",
        entity_id=user.id,
        before=before,
        after={"name": user.name, "role": membership.role, "status": membership.status},
    )
    db.commit()
    return _user_out(user, membership)


@router.post("/users/{user_id}/reset-password")
def reset_password(
    user_id: str, ctx: AuthContext = Depends(access(OWNER)), db: Session = Depends(get_db)
) -> dict:
    user, membership = _managed(db, ctx, user_id)
    temp = security.temporary_password()
    user.password_hash = security.hash_password(temp)
    user.must_change_password = True
    user.failed_login_count = 0
    user.locked_until = None
    db.execute(
        RefreshSession.__table__.update()
        .where(RefreshSession.user_id == user.id, RefreshSession.revoked_at.is_(None))
        .values(revoked_at=func.now())
    )
    audit.record(
        db,
        tenant_id=ctx.tenant.id,
        actor_user_id=ctx.user.id,
        action="user.reset_password",
        entity_type="user",
        entity_id=user.id,
    )
    db.commit()
    return {**_user_out(user, membership), "temporary_password": temp}


@router.post("/users/{user_id}/reset-mfa")
def reset_mfa(user_id: str, ctx: AuthContext = Depends(access(OWNER)), db: Session = Depends(get_db)) -> dict:
    user, membership = _managed(db, ctx, user_id)
    user.mfa_enabled = False
    user.mfa_secret_enc = None
    user.mfa_last_step = None
    audit.record(
        db,
        tenant_id=ctx.tenant.id,
        actor_user_id=ctx.user.id,
        action="user.reset_mfa",
        entity_type="user",
        entity_id=user.id,
    )
    db.commit()
    return _user_out(user, membership)


# ---- payment methods (service: orders; owner-only writes) -------------------------------------
_DETAIL_RULES: dict[str, dict[str, str]] = {
    "mpesa_paybill": {"paybill_number": r"\d{5,7}", "account_format": r".{1,100}"},
    "mpesa_till": {"till_number": r"\d{5,8}"},
    "mpesa_send_money": {"phone": r"\+?\d{9,15}", "registered_name": r".{1,100}"},
    "bank_transfer": {"bank": r".{1,100}", "account_name": r".{1,100}", "account_number": r"[\w\- ]{4,40}"},
}
_PAYOUT_KEYS = {
    "paybill_number",
    "till_number",
    "phone",
    "account_number",
    "bank",
    "account_name",
    "registered_name",
}


def _check_details(type_: str, details: dict) -> dict:
    rules = _DETAIL_RULES.get(type_, {})
    clean = {}
    for key, value in details.items():
        if not isinstance(value, str | int) or len(str(value)) > 200:
            raise ApiError(422, f"Invalid value for '{key}'.", "invalid_details")
        clean[key] = str(value).strip()
    for key, pattern in rules.items():
        if not re.fullmatch(pattern, clean.get(key, "")):
            raise ApiError(422, f"'{key}' is missing or not in the expected format.", "invalid_details")
    return clean


class PaymentMethodIn(BaseModel):
    model_config = Strict
    type: Literal[PAYMENT_TYPES]  # type: ignore[valid-type]
    label: str = Field(min_length=1, max_length=100)
    details: dict = Field(default_factory=dict)
    instructions_en: str | None = Field(None, max_length=1000)
    instructions_sw: str | None = Field(None, max_length=1000)
    requires_reference: bool = False
    enabled: bool = True
    sort_order: int = Field(0, ge=0, le=1000)


class PaymentMethodPatch(BaseModel):
    model_config = Strict
    label: str | None = Field(None, min_length=1, max_length=100)
    details: dict | None = None
    instructions_en: str | None = Field(None, max_length=1000)
    instructions_sw: str | None = Field(None, max_length=1000)
    requires_reference: bool | None = None
    enabled: bool | None = None
    sort_order: int | None = Field(None, ge=0, le=1000)


PM_FIELDS = [
    "type",
    "label",
    "details",
    "instructions_en",
    "instructions_sw",
    "requires_reference",
    "enabled",
    "sort_order",
]


def _pm_out(pm: PaymentMethod) -> dict:
    return {"id": pm.id, **audit.snapshot(pm, PM_FIELDS)}


@router.get("/payment-methods")
def list_payment_methods(
    ctx: AuthContext = Depends(access(ANY_ROLE, "orders")), db: Session = Depends(get_db)
) -> list[dict]:
    rows = db.scalars(
        select(PaymentMethod)
        .where(PaymentMethod.tenant_id == ctx.tenant.id)
        .order_by(PaymentMethod.sort_order, PaymentMethod.label)
    )
    return [_pm_out(r) for r in rows]


@router.post("/payment-methods", status_code=201)
def create_payment_method(
    body: PaymentMethodIn,
    background: BackgroundTasks,
    ctx: AuthContext = Depends(access(OWNER, "orders")),
    db: Session = Depends(get_db),
) -> dict:
    pm = PaymentMethod(
        tenant_id=ctx.tenant.id,
        created_by=ctx.user.id,
        updated_by=ctx.user.id,
        **{**body.model_dump(), "details": _check_details(body.type, body.details)},
    )
    db.add(pm)
    db.flush()
    audit.record(
        db,
        tenant_id=ctx.tenant.id,
        actor_user_id=ctx.user.id,
        action="payment_method.create",
        entity_type="payment_method",
        entity_id=pm.id,
        after=audit.snapshot(pm, PM_FIELDS),
    )
    db.commit()
    background.add_task(
        send_platform_alert,
        f"Payment method added: {ctx.tenant.name}",
        f"Tenant {ctx.tenant.slug}: '{pm.label}' ({pm.type}) was added by {ctx.user.email}.",
    )
    return _pm_out(pm)


@router.patch("/payment-methods/{pm_id}")
def patch_payment_method(
    pm_id: str,
    body: PaymentMethodPatch,
    background: BackgroundTasks,
    ctx: AuthContext = Depends(access(OWNER, "orders")),
    db: Session = Depends(get_db),
) -> dict:
    pm = _get(db, PaymentMethod, ctx, pm_id)
    before = audit.snapshot(pm, PM_FIELDS)
    data = body.model_dump(exclude_unset=True)
    if "details" in data:
        data["details"] = _check_details(pm.type, data["details"] or {})
    payout_changed = "details" in data and any(
        (data["details"].get(k) != (pm.details or {}).get(k))
        for k in _PAYOUT_KEYS
        if k in data["details"] or k in (pm.details or {})
    )
    for key, value in data.items():
        setattr(pm, key, value)
    pm.updated_by = ctx.user.id
    audit.record(
        db,
        tenant_id=ctx.tenant.id,
        actor_user_id=ctx.user.id,
        action="payment_method.payout_change" if payout_changed else "payment_method.update",
        entity_type="payment_method",
        entity_id=pm.id,
        before=before,
        after=audit.snapshot(pm, PM_FIELDS),
    )
    db.commit()
    if payout_changed:  # redirecting payments is a classic fraud route: alert the platform administrator
        background.add_task(
            send_platform_alert,
            f"PAYOUT DETAILS CHANGED: {ctx.tenant.name}",
            f"Tenant {ctx.tenant.slug}: payout details of '{pm.label}' were changed by "
            f"{ctx.user.email}. If this was not expected, investigate.",
        )
    return _pm_out(pm)


# ---- FAQs (service: whatsapp_ai) --------------------------------------------------------------
class FaqIn(BaseModel):
    model_config = Strict
    language: Literal["en", "sw"]
    question: str = Field(min_length=1, max_length=500)
    answer: str = Field(min_length=1, max_length=2000)
    active: bool = True


class FaqPatch(BaseModel):
    model_config = Strict
    language: Literal["en", "sw"] | None = None
    question: str | None = Field(None, min_length=1, max_length=500)
    answer: str | None = Field(None, min_length=1, max_length=2000)
    active: bool | None = None


FAQ_FIELDS = ["language", "question", "answer", "active"]


def _faq_out(f: FaqEntry) -> dict:
    return {"id": f.id, **audit.snapshot(f, FAQ_FIELDS)}


@router.get("/faqs")
def list_faqs(
    language: Literal["en", "sw"] | None = Query(None),
    ctx: AuthContext = Depends(access(ANY_ROLE, "whatsapp_ai")),
    db: Session = Depends(get_db),
) -> list[dict]:
    q = (
        select(FaqEntry)
        .where(FaqEntry.tenant_id == ctx.tenant.id)
        .order_by(FaqEntry.language, FaqEntry.question)
    )
    if language:
        q = q.where(FaqEntry.language == language)
    return [_faq_out(f) for f in db.scalars(q)]


@router.post("/faqs", status_code=201)
def create_faq(
    body: FaqIn, ctx: AuthContext = Depends(access(WRITERS, "whatsapp_ai")), db: Session = Depends(get_db)
) -> dict:
    faq = FaqEntry(tenant_id=ctx.tenant.id, updated_by=ctx.user.id, **body.model_dump())
    db.add(faq)
    db.flush()
    audit.record(
        db,
        tenant_id=ctx.tenant.id,
        actor_user_id=ctx.user.id,
        action="faq.create",
        entity_type="faq",
        entity_id=faq.id,
        after=audit.snapshot(faq, FAQ_FIELDS),
    )
    db.commit()
    return _faq_out(faq)


@router.patch("/faqs/{faq_id}")
def patch_faq(
    faq_id: str,
    body: FaqPatch,
    ctx: AuthContext = Depends(access(WRITERS, "whatsapp_ai")),
    db: Session = Depends(get_db),
) -> dict:
    faq = _get(db, FaqEntry, ctx, faq_id)
    before = audit.snapshot(faq, FAQ_FIELDS)
    for key, value in body.model_dump(exclude_unset=True).items():
        setattr(faq, key, value)
    faq.updated_by = ctx.user.id
    audit.record(
        db,
        tenant_id=ctx.tenant.id,
        actor_user_id=ctx.user.id,
        action="faq.update",
        entity_type="faq",
        entity_id=faq.id,
        before=before,
        after=audit.snapshot(faq, FAQ_FIELDS),
    )
    db.commit()
    return _faq_out(faq)


@router.delete("/faqs/{faq_id}", status_code=204)
def delete_faq(
    faq_id: str, ctx: AuthContext = Depends(access(WRITERS, "whatsapp_ai")), db: Session = Depends(get_db)
) -> Response:
    faq = _get(db, FaqEntry, ctx, faq_id)
    audit.record(
        db,
        tenant_id=ctx.tenant.id,
        actor_user_id=ctx.user.id,
        action="faq.delete",
        entity_type="faq",
        entity_id=faq.id,
        before=audit.snapshot(faq, FAQ_FIELDS),
    )
    db.delete(faq)
    db.commit()
    return Response(status_code=204)


# ---- delivery zones and pickup locations (service: orders; owner-only writes) ------------------
class ZoneIn(BaseModel):
    model_config = Strict
    name: str = Field(min_length=1, max_length=100)
    fee: Money
    active: bool = True
    notes: str | None = Field(None, max_length=500)


class ZonePatch(BaseModel):
    model_config = Strict
    name: str | None = Field(None, min_length=1, max_length=100)
    fee: Money | None = None
    active: bool | None = None
    notes: str | None = Field(None, max_length=500)


ZONE_FIELDS = ["name", "fee", "active", "notes"]


def _zone_out(z: DeliveryZone) -> dict:
    return {"id": z.id, **audit.snapshot(z, ZONE_FIELDS)}


@router.get("/delivery-zones")
def list_zones(
    ctx: AuthContext = Depends(access(ANY_ROLE, "orders")), db: Session = Depends(get_db)
) -> list[dict]:
    rows = db.scalars(
        select(DeliveryZone).where(DeliveryZone.tenant_id == ctx.tenant.id).order_by(DeliveryZone.name)
    )
    return [_zone_out(z) for z in rows]


@router.post("/delivery-zones", status_code=201)
def create_zone(
    body: ZoneIn, ctx: AuthContext = Depends(access(OWNER, "orders")), db: Session = Depends(get_db)
) -> dict:
    zone = DeliveryZone(tenant_id=ctx.tenant.id, **body.model_dump())
    db.add(zone)
    db.flush()
    audit.record(
        db,
        tenant_id=ctx.tenant.id,
        actor_user_id=ctx.user.id,
        action="delivery_zone.create",
        entity_type="delivery_zone",
        entity_id=zone.id,
        after=audit.snapshot(zone, ZONE_FIELDS),
    )
    db.commit()
    return _zone_out(zone)


@router.patch("/delivery-zones/{zone_id}")
def patch_zone(
    zone_id: str,
    body: ZonePatch,
    ctx: AuthContext = Depends(access(OWNER, "orders")),
    db: Session = Depends(get_db),
) -> dict:
    zone = _get(db, DeliveryZone, ctx, zone_id)
    before = audit.snapshot(zone, ZONE_FIELDS)
    for key, value in body.model_dump(exclude_unset=True).items():
        setattr(zone, key, value)
    audit.record(
        db,
        tenant_id=ctx.tenant.id,
        actor_user_id=ctx.user.id,
        action="delivery_zone.update",
        entity_type="delivery_zone",
        entity_id=zone.id,
        before=before,
        after=audit.snapshot(zone, ZONE_FIELDS),
    )
    db.commit()
    return _zone_out(zone)


class LocationIn(BaseModel):
    model_config = Strict
    name: str = Field(min_length=1, max_length=100)
    address: str = Field(min_length=1, max_length=500)
    pickup_enabled: bool = True
    hours: str | None = Field(None, max_length=1000)


class LocationPatch(BaseModel):
    model_config = Strict
    name: str | None = Field(None, min_length=1, max_length=100)
    address: str | None = Field(None, min_length=1, max_length=500)
    pickup_enabled: bool | None = None
    hours: str | None = Field(None, max_length=1000)


LOC_FIELDS = ["name", "address", "pickup_enabled", "hours"]


def _loc_out(loc: StoreLocation) -> dict:
    return {"id": loc.id, **audit.snapshot(loc, LOC_FIELDS)}


@router.get("/locations")
def list_locations(
    ctx: AuthContext = Depends(access(ANY_ROLE, "orders")), db: Session = Depends(get_db)
) -> list[dict]:
    rows = db.scalars(
        select(StoreLocation).where(StoreLocation.tenant_id == ctx.tenant.id).order_by(StoreLocation.name)
    )
    return [_loc_out(r) for r in rows]


@router.post("/locations", status_code=201)
def create_location(
    body: LocationIn, ctx: AuthContext = Depends(access(OWNER, "orders")), db: Session = Depends(get_db)
) -> dict:
    loc = StoreLocation(tenant_id=ctx.tenant.id, **body.model_dump())
    db.add(loc)
    db.flush()
    audit.record(
        db,
        tenant_id=ctx.tenant.id,
        actor_user_id=ctx.user.id,
        action="location.create",
        entity_type="location",
        entity_id=loc.id,
        after=audit.snapshot(loc, LOC_FIELDS),
    )
    db.commit()
    return _loc_out(loc)


@router.patch("/locations/{loc_id}")
def patch_location(
    loc_id: str,
    body: LocationPatch,
    ctx: AuthContext = Depends(access(OWNER, "orders")),
    db: Session = Depends(get_db),
) -> dict:
    loc = _get(db, StoreLocation, ctx, loc_id)
    before = audit.snapshot(loc, LOC_FIELDS)
    for key, value in body.model_dump(exclude_unset=True).items():
        setattr(loc, key, value)
    audit.record(
        db,
        tenant_id=ctx.tenant.id,
        actor_user_id=ctx.user.id,
        action="location.update",
        entity_type="location",
        entity_id=loc.id,
        before=before,
        after=audit.snapshot(loc, LOC_FIELDS),
    )
    db.commit()
    return _loc_out(loc)


# ---- audit log (owner) ------------------------------------------------------------------------
@router.get("/audit-logs")
def list_audit_logs(
    action: str | None = Query(None, max_length=60),
    page: PageParams = Depends(),
    ctx: AuthContext = Depends(access(OWNER)),
    db: Session = Depends(get_db),
) -> dict:
    q = select(AuditLog).where(AuditLog.tenant_id == ctx.tenant.id)
    if action:
        q = q.where(AuditLog.action == action)
    rows, next_cursor = paginate(db, q, AuditLog, page)
    return {
        "items": [
            {
                "id": r.id,
                "action": r.action,
                "entity_type": r.entity_type,
                "entity_id": r.entity_id,
                "actor_user_id": r.actor_user_id,
                "before": r.before,
                "after": r.after,
                "created_at": r.created_at,
            }
            for r in rows
        ],
        "next_cursor": next_cursor,
    }


class PaymentReferenceIn(BaseModel):
    model_config = Strict
    payment_reference: str = Field(min_length=4, max_length=100)


@router.put("/subscription/payment-reference")
def set_payment_reference(
    payload: PaymentReferenceIn, ctx: AuthContext = Depends(current_context), db: Session = Depends(get_db)
) -> dict:
    """While waiting for approval, the owner can add the payment reference from their payment message.

    It only records the reference for the administrator to check. It never changes the plan or billing mode.
    """
    from app.routers.auth import subscription_state

    if ctx.role != "owner":
        raise ApiError(403, "Only the owner can do this.", "forbidden")
    if ctx.tenant.status != "pending":
        raise ApiError(409, "Your business is already active.", "not_pending")
    ctx.tenant.payment_reference = " ".join(payload.payment_reference.split())[:100]
    audit.record(
        db,
        tenant_id=ctx.tenant.id,
        actor_user_id=ctx.user.id,
        action="business.payment_reference_added",
        entity_type="tenant",
        entity_id=ctx.tenant.id,
    )  # the reference itself stays out of the audit trail
    db.commit()
    return subscription_state(ctx.tenant)
