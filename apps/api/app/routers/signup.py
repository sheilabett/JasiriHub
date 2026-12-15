"""Public self-serve signup: creates a pending business with no services until an administrator approves."""

import logging

from fastapi import APIRouter, BackgroundTasks, Depends, Request
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from app import notifications, platform_ops
from app.config import settings
from app.db import get_platform_db
from app.errors import ApiError
from app.plans import PLANS
from app.platform_ops import PlatformError
from app.ratelimit import SlidingWindowLimiter
from app.service_catalog import SERVICES

logger = logging.getLogger("jasirihub.signup")
router = APIRouter(prefix="/api/v1/signup", tags=["signup"])
signup_limiter = SlidingWindowLimiter()


class SignupIn(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    business_name: str = Field(min_length=1, max_length=200)
    owner_name: str = Field(min_length=1, max_length=200)
    owner_email: str = Field(min_length=3, max_length=254)
    owner_phone: str | None = Field(default=None, max_length=30)
    password: str = Field(min_length=1, max_length=200)
    plan: str = Field(min_length=1, max_length=20)
    mode: str = Field(min_length=1, max_length=10)  # trial | paid
    payment_reference: str | None = Field(default=None, max_length=100)
    website: str = Field(default="", max_length=200)  # honeypot: people leave it empty


@router.get("/plans")
def plans() -> dict:
    """What a business can choose, with the prices and payment instructions the administrator configured."""
    return {
        "plans": [
            {
                "key": p.key,
                "label": p.label,
                "description": p.description,
                "price": p.price,
                "services": [SERVICES[k].label for k in p.services],
            }
            for p in PLANS.values()
        ],
        "payment_instructions": settings.signup_payment_instructions,
        "trial_hours": settings.trial_hours,
    }


@router.post("", status_code=201)
def sign_up(
    payload: SignupIn,
    request: Request,
    background: BackgroundTasks,
    db: Session = Depends(get_platform_db),
) -> dict:
    ip = request.client.host if request.client else "unknown"
    if not signup_limiter.allow(ip, settings.signup_ip_limit, settings.signup_ip_window_seconds):
        raise ApiError(
            429,
            "Too many sign-ups from this connection. Please try again later.",
            "rate_limited",
            {"Retry-After": str(settings.signup_ip_window_seconds)},
        )
    done = {"status": "pending", "message": "Thank you. We will review your business and activate it soon."}
    if payload.website:  # a bot filled the hidden field: pretend it worked, store nothing
        logger.info("signup ignored (honeypot)")
        return done
    try:
        tenant = platform_ops.register_business(
            db,
            business_name=payload.business_name,
            owner_name=payload.owner_name,
            owner_email=payload.owner_email,
            owner_phone=payload.owner_phone,
            password=payload.password,
            plan=payload.plan,
            mode=payload.mode,
            payment_reference=payload.payment_reference,
        )
    except PlatformError as exc:
        db.rollback()
        raise ApiError(exc.status, exc.message, exc.code) from None
    db.commit()
    background.add_task(
        notifications.send_platform_alert,
        "JasiriHub: new business waiting for approval",
        f"'{tenant.name}' signed up for the {payload.plan} plan ({payload.mode}). Review it in the console.",
    )
    return done
