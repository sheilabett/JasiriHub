"""Meta WhatsApp webhooks. The request only verifies, stores and acknowledges; work happens in the worker."""

import hmac
import json
import logging

from fastapi import APIRouter, BackgroundTasks, Depends, Query, Request, Response
from fastapi.responses import PlainTextResponse
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.config import settings
from app.db import get_db
from app.errors import ApiError
from app.models import WebhookEvent, WhatsAppAccount
from app.ratelimit import SlidingWindowLimiter
from app.whatsapp import worker
from app.whatsapp.parser import parse_webhook
from app.whatsapp.signature import valid_signature

logger = logging.getLogger("jasirihub.webhooks")
router = APIRouter(prefix="/api/v1/webhooks", tags=["webhooks"])
MAX_BODY = 1_000_000
bad_signature_limiter = SlidingWindowLimiter()


@router.get("/whatsapp", response_class=PlainTextResponse)
def verify(
    mode: str | None = Query(None, alias="hub.mode"),
    token: str | None = Query(None, alias="hub.verify_token"),
    challenge: str | None = Query(None, alias="hub.challenge"),
) -> str:
    """Meta's one-time subscription handshake."""
    if (
        mode == "subscribe"
        and challenge
        and settings.meta_verify_token
        and token
        and hmac.compare_digest(token, settings.meta_verify_token)
    ):
        return challenge
    raise ApiError(403, "Verification failed.", "forbidden")


@router.post("/whatsapp")
async def receive(request: Request, background: BackgroundTasks, db: Session = Depends(get_db)) -> Response:
    client = request.client.host if request.client else "unknown"
    declared = request.headers.get("content-length", "")
    if declared.isdigit() and int(declared) > MAX_BODY:
        raise ApiError(413, "Payload too large.", "payload_too_large")  # refuse before reading it all
    raw = await request.body()  # signature must be checked against the exact bytes received
    if len(raw) > MAX_BODY:
        raise ApiError(413, "Payload too large.", "payload_too_large")
    if not valid_signature(settings.meta_app_secret, raw, request.headers.get("x-hub-signature-256")):
        if not bad_signature_limiter.allow(client, 20, 300):
            raise ApiError(429, "Too many requests.", "rate_limited")
        logger.warning("webhook rejected: bad or missing signature")
        raise ApiError(403, "Invalid signature.", "invalid_signature")
    try:
        body = json.loads(raw)
    except ValueError:
        raise ApiError(400, "Body is not valid JSON.", "invalid_json") from None

    stored = 0
    for parsed in parse_webhook(body):
        account = db.scalar(
            select(WhatsAppAccount).where(
                WhatsAppAccount.phone_number_id == parsed.phone_number_id, WhatsAppAccount.status == "active"
            )
        )
        event = WebhookEvent(
            provider_event_id=parsed.provider_event_id,
            event_type=parsed.event_type,
            phone_number_id=parsed.phone_number_id,
            tenant_id=account.tenant_id if account else None,  # tenant comes from our own mapping only
            payload=parsed.payload,
            status="pending" if account else "ignored",
            last_error=None if account else "unknown phone_number_id",
        )
        db.add(event)
        try:
            db.commit()
            stored += 1
        except IntegrityError:
            db.rollback()  # duplicate delivery: already stored, nothing to do
    if stored and settings.worker_inline:
        background.add_task(worker.run_once, _factory())
    # Always 200 once the bytes are durably handled; Meta retries on anything else.
    return Response(status_code=200)


def _factory():
    from sqlalchemy.orm import sessionmaker

    from app.db import get_engine

    return sessionmaker(bind=get_engine(), expire_on_commit=False)
