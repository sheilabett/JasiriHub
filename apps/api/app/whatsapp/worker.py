"""Background processing of the durable inbox and outbox.

Guarantees (spec 4.3, 27.2): events are stored before they are acknowledged; processing is idempotent
(unique provider ids); a crash leaves work leased then re-claimable; failures retry with bounded
exponential backoff and are then parked for inspection; messages of one conversation are handled in order.
"""

import logging
import random
import threading
import time
from datetime import UTC, datetime, timedelta

from sqlalchemy import and_, exists, or_, select, update
from sqlalchemy.orm import Session, sessionmaker

from app import security
from app.config import settings
from app.db import set_tenant_context
from app.models import (
    Conversation,
    ConversationState,
    Customer,
    Message,
    OutboxEvent,
    Tenant,
    TenantService,
    WebhookEvent,
    WhatsAppAccount,
)
from app.whatsapp import bot
from app.whatsapp.client import get_client
from app.whatsapp.parser import message_text

logger = logging.getLogger("jasirihub.worker")
LEASE_SECONDS = 60
BATCH = 20
STATUS_RANK = {"queued": 0, "sent": 1, "delivered": 2, "read": 3}
SERVICE_WINDOW = timedelta(hours=24)


def _now() -> datetime:
    return datetime.now(UTC)


def _aware(value: datetime | None) -> datetime | None:
    return value if value is None or value.tzinfo else value.replace(tzinfo=UTC)


def _backoff(attempts: int) -> timedelta:
    base = min(2**attempts * 5, 900)  # 10s, 20s, 40s ... capped at 15 minutes
    return timedelta(seconds=base + random.uniform(0, base * 0.2))


def e164(wa_id: str) -> str:
    digits = "".join(c for c in str(wa_id) if c.isdigit())
    return f"+{digits}"


# ---- claiming ---------------------------------------------------------------------------------
def _claim(db: Session, model, extra_filters=(), limit: int = BATCH) -> list:
    """Lease due rows. FOR UPDATE SKIP LOCKED lets several workers run side by side on PostgreSQL."""
    now = _now()
    due = and_(
        model.next_attempt_at <= now,
        or_(
            model.status == "pending",
            and_(model.status == "processing", model.lease_until < now),  # crashed worker: reclaim
        ),
        *extra_filters,
    )
    rows = list(
        db.scalars(
            select(model)
            .where(due)
            .order_by(model.next_attempt_at)
            .limit(limit)
            .with_for_update(skip_locked=True)
        )
    )
    for row in rows:
        row.status = "processing"
        row.lease_until = now + timedelta(seconds=LEASE_SECONDS)
        row.attempts += 1
    db.commit()
    return rows


def _fail(row, error: str, retryable: bool = True) -> None:
    row.last_error = error[:300]
    row.lease_until = None
    if not retryable or row.attempts >= settings.event_max_attempts:
        row.status = "parked"  # needs a human to inspect; never silently dropped
        logger.error("event parked id=%s attempts=%s", row.id, row.attempts)
    else:
        row.status = "pending"
        row.next_attempt_at = _now() + _backoff(row.attempts)


# ---- inbound ----------------------------------------------------------------------------------
def _handle_message(db: Session, event: WebhookEvent, tenant: Tenant, services: set[str]) -> None:
    raw = event.payload["message"]
    kind, text = message_text(raw)
    phone = e164(raw.get("from", ""))
    stamp = datetime.fromtimestamp(int(raw["timestamp"]), tz=UTC) if raw.get("timestamp") else _now()

    customer = db.scalar(
        select(Customer).where(Customer.tenant_id == tenant.id, Customer.phone_e164 == phone)
    )
    if customer is None:
        customer = Customer(tenant_id=tenant.id, phone_e164=phone)
        db.add(customer)
        db.flush()
    if event.payload.get("contact_name"):
        customer.display_name = str(event.payload["contact_name"])[:200]

    conversation = db.scalar(
        select(Conversation).where(
            Conversation.tenant_id == tenant.id, Conversation.customer_id == customer.id
        )
    )
    if conversation is None:
        conversation = Conversation(tenant_id=tenant.id, customer_id=customer.id)
        db.add(conversation)
        db.flush()
    if conversation.status == "closed":
        conversation.status = "bot"
    last_in = _aware(conversation.last_customer_message_at)
    if last_in is None or stamp > last_in:
        conversation.last_customer_message_at = stamp
    conversation.last_message_at = max(filter(None, [_aware(conversation.last_message_at), stamp]))

    provider_id = raw["id"]
    if db.scalar(
        select(Message.id).where(Message.tenant_id == tenant.id, Message.provider_message_id == provider_id)
    ):
        return  # already stored (duplicate delivery): no second side effect
    db.add(
        Message(
            tenant_id=tenant.id,
            conversation_id=conversation.id,
            direction="in",
            sender="customer",
            provider_message_id=provider_id,
            type=kind,
            body=text or None,
            status="received",
            created_at=stamp,
        )
    )

    state = db.scalar(select(ConversationState).where(ConversationState.conversation_id == conversation.id))
    if state is None:
        state = ConversationState(tenant_id=tenant.id, conversation_id=conversation.id, context={})
        db.add(state)
        db.flush()

    if conversation.status == "handover":
        return  # a person owns this conversation; the assistant stays silent
    if not text:  # image, voice note, location, sticker...: we read text only
        if customer.opt_out_at is not None:
            return
        lang = customer.language or tenant.default_language
        reply = bot.TEXT[lang]["human"]
        conversation.status = "handover"
        _queue_reply(db, tenant, conversation, customer, reply, "bot")
        return

    result = bot.compose(
        db,
        tenant,
        services,
        text,
        language=customer.language,
        context=state.context,
        opted_out=customer.opt_out_at is not None,
    )
    customer.language = result.language
    state.context = result.context
    state.state = "menu" if result.context.get("menu") else "idle"
    if result.opt_out is True:
        customer.opt_out_at = _now()
    elif result.opt_out is False:
        customer.opt_out_at = None
    if result.handover:
        conversation.status = "handover"
    if result.reply:
        _queue_reply(db, tenant, conversation, customer, result.reply, "bot")


def _queue_reply(
    db: Session,
    tenant: Tenant,
    conversation: Conversation,
    customer: Customer,
    body: str,
    sender: str,
    actor_user_id: str | None = None,
) -> Message:
    message = Message(
        tenant_id=tenant.id,
        conversation_id=conversation.id,
        direction="out",
        sender=sender,
        actor_user_id=actor_user_id,
        body=body,
        status="queued",
    )
    db.add(message)
    db.flush()
    db.add(OutboxEvent(tenant_id=tenant.id, message_id=message.id, to_phone=customer.phone_e164, body=body))
    conversation.last_message_at = _now()
    return message


def queue_staff_reply(
    db: Session, tenant: Tenant, conversation: Conversation, customer: Customer, body: str, actor_user_id: str
) -> Message:
    return _queue_reply(db, tenant, conversation, customer, body, "staff", actor_user_id)


def _handle_status(db: Session, event: WebhookEvent, tenant: Tenant) -> None:
    status = event.payload["status"]
    state, provider_id = status.get("status"), status.get("id")
    message = db.scalar(
        select(Message).where(Message.tenant_id == tenant.id, Message.provider_message_id == provider_id)
    )
    if message is None:
        return  # status for a message we do not know (yet): nothing to update
    if state == "failed":
        message.status = "failed"
        errors = status.get("errors") or [{}]
        message.error_code = str(errors[0].get("code", "failed"))[:40]
    elif state in STATUS_RANK and STATUS_RANK[state] > STATUS_RANK.get(message.status, -1):
        message.status = state  # never move backwards (statuses can arrive out of order)


def process_inbound(factory: sessionmaker) -> int:
    """Claim and process due inbound events. Returns how many were handled."""
    with factory() as db:
        # Ordering: hold a message while an earlier message for the same WhatsApp number is unfinished.
        # (Stricter than per-customer, simple, and a poison event is parked after bounded retries.)
        earlier = WebhookEvent.__table__.alias("earlier")
        blocking = ~exists().where(
            earlier.c.phone_number_id == WebhookEvent.phone_number_id,
            earlier.c.received_at < WebhookEvent.received_at,
            earlier.c.status.in_(["pending", "processing"]),
            earlier.c.event_type == "message",
        ) | (WebhookEvent.event_type == "status")
        events = _claim(db, WebhookEvent, extra_filters=(blocking,))
        ids = [e.id for e in events]
    handled = 0
    for event_id in ids:
        with factory() as db:
            event = db.get(WebhookEvent, event_id)
            try:
                tenant = db.get(Tenant, event.tenant_id) if event.tenant_id else None
                if tenant is None or tenant.status != "active" or tenant.restriction():
                    event.status, event.last_error = "ignored", "no active tenant for this number"
                else:
                    set_tenant_context(db, tenant.id)
                    services = set(
                        db.scalars(
                            select(TenantService.service_key).where(TenantService.tenant_id == tenant.id)
                        )
                    )
                    if "whatsapp_ai" not in services:
                        event.status, event.last_error = "ignored", "service not enabled"
                    elif event.event_type == "message":
                        _handle_message(db, event, tenant, services)
                        event.status, event.processed_at = "processed", _now()
                    else:
                        _handle_status(db, event, tenant)
                        event.status, event.processed_at = "processed", _now()
                event.lease_until = None
                db.commit()
                handled += 1
            except Exception as exc:  # noqa: BLE001  one bad event must not stop the queue
                db.rollback()
                event = db.get(WebhookEvent, event_id)
                _fail(event, f"{type(exc).__name__}: {str(exc)[:200]}")
                db.commit()
                logger.warning("inbound event failed id=%s error=%s", event_id, type(exc).__name__)
    return handled


# ---- outbound ---------------------------------------------------------------------------------
def process_outbox(factory: sessionmaker) -> int:
    with factory() as db:
        jobs = _claim(db, OutboxEvent)
        ids = [j.id for j in jobs]
    handled = 0
    for job_id in ids:
        with factory() as db:
            job = db.get(OutboxEvent, job_id)
            try:
                _send_one(db, job)
                db.commit()
                handled += 1
            except Exception as exc:  # noqa: BLE001
                db.rollback()
                job = db.get(OutboxEvent, job_id)
                _fail(job, f"{type(exc).__name__}: {str(exc)[:200]}")
                db.commit()
                logger.warning("outbound job failed id=%s error=%s", job_id, type(exc).__name__)
    return handled


def _send_one(db: Session, job: OutboxEvent) -> None:
    set_tenant_context(db, job.tenant_id)
    message = db.get(Message, job.message_id)
    conversation = db.get(Conversation, message.conversation_id)
    customer = db.get(Customer, conversation.customer_id)
    tenant = db.get(Tenant, job.tenant_id)
    account = db.scalar(
        select(WhatsAppAccount).where(
            WhatsAppAccount.tenant_id == job.tenant_id, WhatsAppAccount.status == "active"
        )
    )

    def block(reason: str) -> None:
        job.status, job.lease_until, job.last_error = "blocked", None, reason
        message.status, message.error_code = "blocked", reason

    if tenant.status != "active" or tenant.restriction():
        return block("tenant_inactive")
    if account is None:
        return block("no_whatsapp_account")
    if customer.opt_out_at is not None and message.sender != "bot":
        return block("customer_opted_out")
    # Free-form messages are only allowed inside the 24h customer-service window (spec 20).
    last_in = _aware(conversation.last_customer_message_at)
    if last_in is None or _now() - last_in > SERVICE_WINDOW:
        return block("outside_service_window")

    token = security.decrypt_secret(account.access_token_enc)
    if token is None:
        return block("token_unreadable")
    result = get_client().send_text(account.phone_number_id, token, job.to_phone, job.body)
    if result.ok:
        job.status, job.sent_at, job.lease_until = "sent", _now(), None
        message.status, message.provider_message_id = "sent", result.provider_message_id
    elif result.retryable:
        _fail(job, f"provider:{result.error_code}")
        if job.status == "parked":
            message.status, message.error_code = "failed", result.error_code
    else:
        _fail(job, f"provider:{result.error_code}", retryable=False)
        message.status, message.error_code = "failed", result.error_code


def run_once(factory: sessionmaker) -> int:
    return process_inbound(factory) + process_outbox(factory)


# ---- running ----------------------------------------------------------------------------------
def run_forever(factory: sessionmaker, stop: threading.Event | None = None) -> None:
    stop = stop or threading.Event()
    while not stop.is_set():
        try:
            if run_once(factory) == 0:
                stop.wait(settings.worker_poll_seconds)
        except Exception:  # noqa: BLE001  the loop itself must survive transient database errors
            logger.exception("worker loop error")
            stop.wait(5)


def purge_old_events(db: Session, days: int = 30) -> int:
    """Retention (spec 21.4): raw provider payloads are deleted after `days`; processed and ignored only."""
    cutoff = _now() - timedelta(days=days)
    result = db.execute(
        update(WebhookEvent)
        .where(WebhookEvent.received_at < cutoff, WebhookEvent.status.in_(["processed", "ignored"]))
        .values(payload={}, status="purged")
    )
    db.commit()
    return result.rowcount or 0


def sleep_for(seconds: float) -> None:  # pragma: no cover - indirection so tests never sleep
    time.sleep(seconds)
