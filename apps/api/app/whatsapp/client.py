"""Outbound adapter. Provider payloads stay in this module; the rest of the app sees SendResult."""

import logging
from dataclasses import dataclass
from typing import Protocol

import httpx

from app.config import settings

logger = logging.getLogger("jasirihub.whatsapp")


@dataclass
class SendResult:
    ok: bool
    provider_message_id: str | None = None
    retryable: bool = False
    error_code: str | None = None


class WhatsAppClient(Protocol):
    def send_text(self, phone_number_id: str, access_token: str, to_phone: str, body: str) -> SendResult: ...


class MetaCloudClient:
    """Real sends through the WhatsApp Cloud API. Never logs tokens, numbers or message text."""

    def send_text(self, phone_number_id: str, access_token: str, to_phone: str, body: str) -> SendResult:
        url = f"https://graph.facebook.com/{settings.meta_graph_version}/{phone_number_id}/messages"
        payload = {
            "messaging_product": "whatsapp",
            "to": to_phone.lstrip("+"),
            "type": "text",
            "text": {"body": body, "preview_url": False},
        }
        try:
            response = httpx.post(
                url, json=payload, headers={"Authorization": f"Bearer {access_token}"}, timeout=15
            )
        except httpx.HTTPError as exc:
            logger.warning("whatsapp send transport error=%s", type(exc).__name__)
            return SendResult(False, retryable=True, error_code="transport")
        if response.status_code < 300:
            try:
                return SendResult(True, provider_message_id=response.json()["messages"][0]["id"])
            except (ValueError, KeyError, IndexError):
                return SendResult(False, retryable=False, error_code="bad_response")
        try:
            code = str((response.json().get("error") or {}).get("code", response.status_code))
        except ValueError:
            code = str(response.status_code)
        # 429 and 5xx are transient; auth, policy and validation errors will not fix themselves.
        retryable = response.status_code == 429 or response.status_code >= 500
        logger.warning("whatsapp send rejected status=%s code=%s", response.status_code, code)
        return SendResult(False, retryable=retryable, error_code=code)


class DryRunClient:
    """Pretends to send. The default, so nothing reaches real customers until live mode is chosen."""

    def __init__(self) -> None:
        self.sent: list[tuple[str, str]] = []

    def send_text(self, phone_number_id: str, access_token: str, to_phone: str, body: str) -> SendResult:
        self.sent.append((to_phone, body))
        logger.info("whatsapp dry-run send recorded")
        return SendResult(True, provider_message_id=f"dryrun.{len(self.sent)}.{abs(hash(body)) % 10**8}")


_dry_run = DryRunClient()


def get_client() -> WhatsAppClient:
    return MetaCloudClient() if settings.whatsapp_send_mode == "live" else _dry_run
