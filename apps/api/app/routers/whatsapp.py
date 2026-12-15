"""Tenant-facing WhatsApp endpoints (service: whatsapp_ai): connect a number, handle conversations."""

from datetime import UTC, datetime, timedelta

from fastapi import APIRouter, BackgroundTasks, Depends, Query, Response
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app import audit, security
from app.config import settings
from app.db import get_db
from app.deps import ANY_ROLE, OWNER, WRITERS, AuthContext, access
from app.errors import ApiError
from app.models import Conversation, Customer, Message, WhatsAppAccount
from app.pagination import PageParams, paginate
from app.whatsapp import worker

router = APIRouter(prefix="/api/v1", tags=["whatsapp"])
SERVICE = "whatsapp_ai"
Strict = ConfigDict(extra="forbid", str_strip_whitespace=True)


# ---- connecting the tenant's own number --------------------------------------------------------
class AccountIn(BaseModel):
    model_config = Strict
    phone_number_id: str = Field(pattern=r"^\d{5,40}$")
    waba_id: str | None = Field(None, pattern=r"^\d{5,40}$")
    display_number: str | None = Field(None, max_length=25)
    access_token: str = Field(min_length=20, max_length=1000)


def _account_out(account: WhatsAppAccount | None) -> dict:
    if account is None:
        return {"connected": False}
    return {
        "connected": account.status == "active",
        "status": account.status,
        "phone_number_id": account.phone_number_id,
        "waba_id": account.waba_id,
        "display_number": account.display_number,
        "token_hint": f"…{account.token_hint}" if account.token_hint else None,
        "send_mode": settings.whatsapp_send_mode,
    }


def _tenant_account(db: Session, ctx: AuthContext) -> WhatsAppAccount | None:
    return db.scalar(select(WhatsAppAccount).where(WhatsAppAccount.tenant_id == ctx.tenant.id))


@router.get("/business/whatsapp-account")
def get_account(ctx: AuthContext = Depends(access(ANY_ROLE, SERVICE)), db: Session = Depends(get_db)) -> dict:
    return _account_out(_tenant_account(db, ctx))


@router.put("/business/whatsapp-account")
def connect_account(
    body: AccountIn, ctx: AuthContext = Depends(access(OWNER, SERVICE)), db: Session = Depends(get_db)
) -> dict:
    other = db.scalar(
        select(WhatsAppAccount).where(
            WhatsAppAccount.phone_number_id == body.phone_number_id,
            WhatsAppAccount.tenant_id != ctx.tenant.id,
        )
    )
    if other is not None:
        raise ApiError(409, "That WhatsApp number is already connected to another business.", "number_in_use")
    account = _tenant_account(db, ctx)
    before = {"phone_number_id": account.phone_number_id, "status": account.status} if account else None
    fields = {
        "phone_number_id": body.phone_number_id,
        "waba_id": body.waba_id,
        "display_number": body.display_number,
        "access_token_enc": security.encrypt_secret(body.access_token),
        "token_hint": body.access_token[-4:],
        "status": "active",
    }
    if account is None:
        account = WhatsAppAccount(tenant_id=ctx.tenant.id, **fields)
        db.add(account)
    else:
        for key, value in fields.items():
            setattr(account, key, value)
    audit.record(
        db,
        tenant_id=ctx.tenant.id,
        actor_user_id=ctx.user.id,
        action="whatsapp.connect",
        entity_type="whatsapp_account",
        entity_id=account.id,
        before=before,
        after={"phone_number_id": body.phone_number_id, "status": "active"},
    )  # never the token
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise ApiError(
            409, "That WhatsApp number is already connected to another business.", "number_in_use"
        ) from None
    return _account_out(account)


@router.delete("/business/whatsapp-account", status_code=204)
def disconnect_account(
    ctx: AuthContext = Depends(access(OWNER, SERVICE)), db: Session = Depends(get_db)
) -> Response:
    account = _tenant_account(db, ctx)
    if account is None:
        raise ApiError(404, "No WhatsApp number is connected.", "not_found")
    account.status = "disconnected"
    account.access_token_enc = security.encrypt_secret("revoked")
    account.token_hint = None
    audit.record(
        db,
        tenant_id=ctx.tenant.id,
        actor_user_id=ctx.user.id,
        action="whatsapp.disconnect",
        entity_type="whatsapp_account",
        entity_id=account.id,
    )
    db.commit()
    return Response(status_code=204)


# ---- conversations ----------------------------------------------------------------------------
class ReplyIn(BaseModel):
    model_config = Strict
    body: str = Field(min_length=1, max_length=1000)


def _conversation(db: Session, ctx: AuthContext, conversation_id: str) -> tuple[Conversation, Customer]:
    row = db.execute(
        select(Conversation, Customer)
        .join(Customer, Customer.id == Conversation.customer_id)
        .where(Conversation.id == conversation_id, Conversation.tenant_id == ctx.tenant.id)
    ).first()
    if row is None:
        raise ApiError(404, "Conversation not found.", "not_found")
    return row[0], row[1]


def _conv_out(c: Conversation, customer: Customer, preview: str | None = None) -> dict:
    return {
        "id": c.id,
        "status": c.status,
        "assigned_user_id": c.assigned_user_id,
        "last_message_at": c.last_message_at,
        "last_customer_message_at": c.last_customer_message_at,
        "customer": {
            "id": customer.id,
            "name": customer.display_name,
            "phone": customer.phone_e164,
            "language": customer.language,
            "opted_out": customer.opt_out_at is not None,
        },
        "preview": preview,
    }


@router.get("/conversations")
def list_conversations(
    status: str | None = Query(None, pattern="^(bot|handover|closed)$"),
    page: PageParams = Depends(),
    ctx: AuthContext = Depends(access(ANY_ROLE, SERVICE)),
    db: Session = Depends(get_db),
) -> dict:
    query = select(Conversation).where(Conversation.tenant_id == ctx.tenant.id)
    if status:
        query = query.where(Conversation.status == status)
    rows, next_cursor = paginate(db, query, Conversation, page)
    items = []
    for c in rows:
        customer = db.get(Customer, c.customer_id)
        last = db.scalar(
            select(Message.body)
            .where(Message.conversation_id == c.id)
            .order_by(Message.created_at.desc())
            .limit(1)
        )
        items.append(_conv_out(c, customer, (last or "")[:120] or None))
    return {"items": items, "next_cursor": next_cursor}


@router.get("/conversations/{conversation_id}")
def get_conversation(
    conversation_id: str, ctx: AuthContext = Depends(access(ANY_ROLE, SERVICE)), db: Session = Depends(get_db)
) -> dict:
    conversation, customer = _conversation(db, ctx, conversation_id)
    return _conv_out(conversation, customer)


@router.get("/conversations/{conversation_id}/messages")
def list_messages(
    conversation_id: str,
    page: PageParams = Depends(),
    ctx: AuthContext = Depends(access(ANY_ROLE, SERVICE)),
    db: Session = Depends(get_db),
) -> dict:
    conversation, _ = _conversation(db, ctx, conversation_id)
    query = select(Message).where(
        Message.tenant_id == ctx.tenant.id, Message.conversation_id == conversation.id
    )
    rows, next_cursor = paginate(db, query, Message, page)
    return {
        "items": [
            {
                "id": m.id,
                "direction": m.direction,
                "sender": m.sender,
                "type": m.type,
                "body": m.body,
                "status": m.status,
                "error_code": m.error_code,
                "created_at": m.created_at,
            }
            for m in rows
        ],
        "next_cursor": next_cursor,
    }


@router.post("/conversations/{conversation_id}/handover")
def take_over(
    conversation_id: str, ctx: AuthContext = Depends(access(WRITERS, SERVICE)), db: Session = Depends(get_db)
) -> dict:
    conversation, customer = _conversation(db, ctx, conversation_id)
    conversation.status, conversation.assigned_user_id = "handover", ctx.user.id
    audit.record(
        db,
        tenant_id=ctx.tenant.id,
        actor_user_id=ctx.user.id,
        action="conversation.handover",
        entity_type="conversation",
        entity_id=conversation.id,
    )
    db.commit()
    return _conv_out(conversation, customer)


@router.post("/conversations/{conversation_id}/handover/release")
def release(
    conversation_id: str, ctx: AuthContext = Depends(access(WRITERS, SERVICE)), db: Session = Depends(get_db)
) -> dict:
    conversation, customer = _conversation(db, ctx, conversation_id)
    conversation.status, conversation.assigned_user_id = "bot", None
    audit.record(
        db,
        tenant_id=ctx.tenant.id,
        actor_user_id=ctx.user.id,
        action="conversation.release",
        entity_type="conversation",
        entity_id=conversation.id,
    )
    db.commit()
    return _conv_out(conversation, customer)


@router.post("/conversations/{conversation_id}/messages", status_code=201)
def staff_reply(
    conversation_id: str,
    body: ReplyIn,
    background: BackgroundTasks,
    ctx: AuthContext = Depends(access(WRITERS, SERVICE)),
    db: Session = Depends(get_db),
) -> dict:
    conversation, customer = _conversation(db, ctx, conversation_id)
    if _tenant_account(db, ctx) is None or _tenant_account(db, ctx).status != "active":
        raise ApiError(409, "Connect a WhatsApp number first.", "no_whatsapp_account")
    if customer.opt_out_at is not None:
        raise ApiError(409, "This customer has opted out of messages.", "customer_opted_out")
    last_in = conversation.last_customer_message_at
    last_in = last_in if last_in is None or last_in.tzinfo else last_in.replace(tzinfo=UTC)
    if last_in is None or datetime.now(UTC) - last_in > timedelta(hours=24):
        raise ApiError(
            409,
            "The 24-hour reply window has closed. The customer must message first, or an "
            "approved template is needed.",
            "outside_service_window",
        )
    message = worker.queue_staff_reply(db, ctx.tenant, conversation, customer, body.body, ctx.user.id)
    conversation.status, conversation.assigned_user_id = (
        "handover",
        ctx.user.id,
    )  # the assistant stops talking
    audit.record(
        db,
        tenant_id=ctx.tenant.id,
        actor_user_id=ctx.user.id,
        action="conversation.staff_reply",
        entity_type="conversation",
        entity_id=conversation.id,
    )  # no message content in the audit log
    db.commit()
    if settings.worker_inline:
        from app.routers.webhooks import _factory

        background.add_task(worker.run_once, _factory())
    return {"id": message.id, "status": message.status}
