from datetime import datetime

from sqlalchemy import ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base
from app.models._common import JSONType, new_id, tz_datetime, utcnow


class WhatsAppAccount(Base):
    """A tenant's own WhatsApp Business number.

    Routing table: webhooks look it up before the tenant is known, so it has no row-level security;
    the token is encrypted and never returned by the API.
    """

    __tablename__ = "whatsapp_accounts"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    tenant_id: Mapped[str] = mapped_column(ForeignKey("tenants.id"), unique=True)
    phone_number_id: Mapped[str] = mapped_column(String(40), unique=True)  # one number maps to one tenant
    waba_id: Mapped[str | None] = mapped_column(String(40), nullable=True)
    display_number: Mapped[str | None] = mapped_column(String(25), nullable=True)
    access_token_enc: Mapped[str] = mapped_column(
        String(1000)
    )  # encrypted at rest, never returned by the API
    token_hint: Mapped[str | None] = mapped_column(String(8), nullable=True)  # last 4 characters for display
    status: Mapped[str] = mapped_column(String(20), default="active")  # active | disconnected
    created_at: Mapped[datetime] = mapped_column(tz_datetime(), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(tz_datetime(), default=utcnow, onupdate=utcnow)


class Customer(Base):
    __tablename__ = "customers"
    __table_args__ = (UniqueConstraint("tenant_id", "phone_e164"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    tenant_id: Mapped[str] = mapped_column(ForeignKey("tenants.id"), index=True)
    phone_e164: Mapped[str] = mapped_column(String(20))
    display_name: Mapped[str | None] = mapped_column(String(200), nullable=True)
    language: Mapped[str | None] = mapped_column(String(5), nullable=True)  # en | sw
    opt_out_at: Mapped[datetime | None] = mapped_column(tz_datetime(), nullable=True)
    created_at: Mapped[datetime] = mapped_column(tz_datetime(), default=utcnow)


class Conversation(Base):
    __tablename__ = "conversations"
    __table_args__ = (UniqueConstraint("tenant_id", "customer_id"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    tenant_id: Mapped[str] = mapped_column(ForeignKey("tenants.id"), index=True)
    customer_id: Mapped[str] = mapped_column(ForeignKey("customers.id"))
    channel: Mapped[str] = mapped_column(String(20), default="whatsapp")
    status: Mapped[str] = mapped_column(String(20), default="bot")  # bot | handover | closed
    assigned_user_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    last_customer_message_at: Mapped[datetime | None] = mapped_column(tz_datetime(), nullable=True)
    last_message_at: Mapped[datetime | None] = mapped_column(tz_datetime(), nullable=True, index=True)
    created_at: Mapped[datetime] = mapped_column(tz_datetime(), default=utcnow)


class Message(Base):
    __tablename__ = "messages"
    __table_args__ = (UniqueConstraint("tenant_id", "provider_message_id"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    tenant_id: Mapped[str] = mapped_column(ForeignKey("tenants.id"), index=True)
    conversation_id: Mapped[str] = mapped_column(ForeignKey("conversations.id"), index=True)
    direction: Mapped[str] = mapped_column(String(3))  # in | out
    sender: Mapped[str] = mapped_column(String(10))  # customer | bot | staff
    actor_user_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    provider_message_id: Mapped[str | None] = mapped_column(String(120), nullable=True)
    type: Mapped[str] = mapped_column(String(20), default="text")
    body: Mapped[str | None] = mapped_column(Text, nullable=True)
    # received | queued | sent | delivered | read | failed | blocked
    status: Mapped[str] = mapped_column(String(15), default="received")
    error_code: Mapped[str | None] = mapped_column(String(40), nullable=True)
    created_at: Mapped[datetime] = mapped_column(tz_datetime(), default=utcnow, index=True)


class ConversationState(Base):
    __tablename__ = "conversation_state"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    tenant_id: Mapped[str] = mapped_column(ForeignKey("tenants.id"), index=True)
    conversation_id: Mapped[str] = mapped_column(ForeignKey("conversations.id"), unique=True)
    state: Mapped[str] = mapped_column(String(30), default="idle")
    context: Mapped[dict] = mapped_column(JSONType, default=dict)
    updated_at: Mapped[datetime] = mapped_column(tz_datetime(), default=utcnow, onupdate=utcnow)


class WebhookEvent(Base):
    """Durable inbox of provider events. Platform queue: read by the worker across tenants."""

    __tablename__ = "webhook_events"
    __table_args__ = (UniqueConstraint("provider", "provider_event_id"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    provider: Mapped[str] = mapped_column(String(20), default="whatsapp")
    provider_event_id: Mapped[str] = mapped_column(String(160))
    event_type: Mapped[str] = mapped_column(String(15))  # message | status
    phone_number_id: Mapped[str] = mapped_column(String(40))
    tenant_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    payload: Mapped[dict] = mapped_column(JSONType)
    status: Mapped[str] = mapped_column(String(15), default="pending", index=True)
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    next_attempt_at: Mapped[datetime] = mapped_column(tz_datetime(), default=utcnow, index=True)
    lease_until: Mapped[datetime | None] = mapped_column(tz_datetime(), nullable=True)
    last_error: Mapped[str | None] = mapped_column(String(300), nullable=True)
    received_at: Mapped[datetime] = mapped_column(tz_datetime(), default=utcnow, index=True)
    processed_at: Mapped[datetime | None] = mapped_column(tz_datetime(), nullable=True)


class OutboxEvent(Base):
    """Durable outbound jobs (messages to send). Platform queue: read by the worker across tenants."""

    __tablename__ = "outbox_events"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    tenant_id: Mapped[str] = mapped_column(ForeignKey("tenants.id"), index=True)
    message_id: Mapped[str] = mapped_column(ForeignKey("messages.id"), unique=True)
    to_phone: Mapped[str] = mapped_column(String(20))
    body: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(15), default="pending", index=True)
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    next_attempt_at: Mapped[datetime] = mapped_column(tz_datetime(), default=utcnow, index=True)
    lease_until: Mapped[datetime | None] = mapped_column(tz_datetime(), nullable=True)
    last_error: Mapped[str | None] = mapped_column(String(300), nullable=True)
    created_at: Mapped[datetime] = mapped_column(tz_datetime(), default=utcnow)
    sent_at: Mapped[datetime | None] = mapped_column(tz_datetime(), nullable=True)
