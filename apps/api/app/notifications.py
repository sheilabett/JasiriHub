import logging

import httpx

from app.config import settings

logger = logging.getLogger("jasirihub.notifications")
RESEND_URL = "https://api.resend.com/emails"


def notifications_enabled() -> bool:
    return bool(settings.resend_api_key and settings.notify_email_to)


def _one_line(value: str, limit: int) -> str:
    return " ".join(value.split())[:limit]


def notify_new_enquiry(data: dict[str, str]) -> None:
    """Email the owner about a new enquiry. Never raises: a failed email must not affect the visitor.

    Logs only the enquiry id and outcome, never names, emails, phone numbers or message text.
    """
    subject = f"New JasiriHub enquiry: {_one_line(data['business_name'], 80)}"
    text = "\n".join(
        [
            "A new consultation request was submitted on the JasiriHub website.",
            "",
            f"Business: {data['business_name']}",
            f"Contact: {data['contact_person']}",
            f"Email: {data['email']}",
            f"Phone / WhatsApp: {data['phone']}",
            f"Business type: {data['business_type']}",
            "",
            "What they want to automate:",
            data["needs"],
            "",
            f"Reference: {data['id']}",
        ]
    )
    try:
        response = httpx.post(
            RESEND_URL,
            headers={"Authorization": f"Bearer {settings.resend_api_key}"},
            json={
                "from": settings.notify_email_from,
                "to": [settings.notify_email_to],
                "reply_to": data["email"],
                "subject": subject,
                "text": text,
            },
            timeout=10,
        )
    except httpx.HTTPError as exc:
        logger.warning("enquiry email not sent id=%s error=%s", data["id"], type(exc).__name__)
        return
    if response.status_code >= 300:
        logger.warning("enquiry email rejected id=%s status=%s", data["id"], response.status_code)
    else:
        logger.info("enquiry email sent id=%s", data["id"])


def send_platform_alert(subject: str, text: str) -> None:
    """Email the platform administrator (NOTIFY_EMAIL_TO). Never raises; no-op when not configured."""
    if not notifications_enabled():
        return
    try:
        response = httpx.post(
            RESEND_URL,
            headers={"Authorization": f"Bearer {settings.resend_api_key}"},
            json={
                "from": settings.notify_email_from,
                "to": [settings.notify_email_to],
                "subject": _one_line(subject, 150),
                "text": text,
            },
            timeout=10,
        )
        if response.status_code >= 300:
            logger.warning("platform alert rejected status=%s", response.status_code)
    except httpx.HTTPError as exc:
        logger.warning("platform alert not sent error=%s", type(exc).__name__)


def send_owner_invite(to: str, owner_name: str, business: str, link: str, hours: int) -> str:
    """Email an owner their one-time sign-up link. Returns sent | not_configured | rejected | failed.

    Never raises and never contains a password. Logs the outcome only, not the address or the link.
    Without a verified sending domain Resend only delivers to the account owner, so other recipients are
    rejected; the console then shows the link so it can be shared another way.
    """
    if not settings.resend_api_key:
        return "not_configured"
    text = "\n".join(
        [
            f"Hello {owner_name},",
            "",
            f"Your JasiriHub account for {business} is ready. Open this link to choose your password:",
            link,
            "",
            f"The link works once and expires in {hours} hours. If it has expired, ask us for a new one.",
            "If you were not expecting this, you can ignore this email.",
        ]
    )
    try:
        response = httpx.post(
            RESEND_URL,
            headers={"Authorization": f"Bearer {settings.resend_api_key}"},
            json={
                "from": settings.notify_email_from,
                "to": [to],
                "subject": f"Set up your JasiriHub account for {_one_line(business, 80)}",
                "text": text,
            },
            timeout=10,
        )
    except httpx.HTTPError as exc:
        logger.warning("owner invite not sent error=%s", type(exc).__name__)
        return "failed"
    if response.status_code >= 300:
        logger.warning("owner invite rejected status=%s", response.status_code)
        return "rejected"
    logger.info("owner invite sent")
    return "sent"
