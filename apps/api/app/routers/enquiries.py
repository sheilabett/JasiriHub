import logging

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Request, status
from sqlalchemy.orm import Session

from app.config import settings
from app.db import get_db
from app.models import Enquiry
from app.notifications import notifications_enabled, notify_new_enquiry
from app.ratelimit import enquiry_limiter
from app.schemas import EnquiryIn, EnquiryReceived

logger = logging.getLogger("jasirihub.enquiries")
router = APIRouter(prefix="/api/v1", tags=["enquiries"])


@router.post("/enquiries", response_model=EnquiryReceived, status_code=status.HTTP_202_ACCEPTED)
def create_enquiry(
    payload: EnquiryIn,
    request: Request,
    background: BackgroundTasks,
    db: Session = Depends(get_db),
) -> EnquiryReceived:
    client = request.client.host if request.client else "unknown"
    if not enquiry_limiter.allow(client, settings.enquiry_rate_limit, settings.enquiry_rate_window_seconds):
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Too many requests. Please try again later.",
            headers={"Retry-After": str(settings.enquiry_rate_window_seconds)},
        )

    if payload.website:
        # Honeypot filled: pretend success, store nothing.
        return EnquiryReceived()

    enquiry = Enquiry(
        business_name=payload.business_name,
        contact_person=payload.contact_person,
        email=str(payload.email),
        phone=payload.phone,
        business_type=payload.business_type,
        needs=payload.needs,
    )
    db.add(enquiry)
    db.commit()
    # Never log names, emails, phone numbers or message text.
    logger.info("enquiry stored id=%s", enquiry.id)
    if notifications_enabled():
        background.add_task(
            notify_new_enquiry,
            {
                "id": enquiry.id,
                "business_name": enquiry.business_name,
                "contact_person": enquiry.contact_person,
                "email": enquiry.email,
                "phone": enquiry.phone,
                "business_type": enquiry.business_type,
                "needs": enquiry.needs,
            },
        )
    return EnquiryReceived(reference=enquiry.id)
