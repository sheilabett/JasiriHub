"""Turn a Meta webhook payload into one normalised event per message or status update."""

from dataclasses import dataclass


@dataclass(frozen=True)
class ParsedEvent:
    provider_event_id: str
    event_type: str  # message | status
    phone_number_id: str
    payload: dict


def parse_webhook(body: dict) -> list[ParsedEvent]:
    """Return the events found. Unknown shapes yield nothing (they are acknowledged, not retried)."""
    events: list[ParsedEvent] = []
    if not isinstance(body, dict) or body.get("object") != "whatsapp_business_account":
        return events
    for entry in body.get("entry") or []:
        for change in entry.get("changes") or []:
            if change.get("field") != "messages":
                continue
            value = change.get("value") or {}
            phone_number_id = str((value.get("metadata") or {}).get("phone_number_id") or "")
            if not phone_number_id:
                continue
            names = {
                str(c.get("wa_id")): (c.get("profile") or {}).get("name") for c in value.get("contacts") or []
            }
            for message in value.get("messages") or []:
                message_id = message.get("id")
                if not message_id:
                    continue
                events.append(
                    ParsedEvent(
                        provider_event_id=str(message_id),
                        event_type="message",
                        phone_number_id=phone_number_id,
                        payload={"message": message, "contact_name": names.get(str(message.get("from")))},
                    )
                )
            for status in value.get("statuses") or []:
                message_id, state = status.get("id"), status.get("status")
                if not message_id or not state:
                    continue
                events.append(
                    ParsedEvent(
                        provider_event_id=f"{message_id}:{state}",
                        event_type="status",
                        phone_number_id=phone_number_id,
                        payload={"status": status},
                    )
                )
    return events


def message_text(message: dict) -> tuple[str, str]:
    """Return (type, text) for an inbound message; text is '' for types we cannot read."""
    kind = message.get("type", "unknown")
    if kind == "text":
        return kind, str((message.get("text") or {}).get("body") or "")
    if kind == "interactive":
        interactive = message.get("interactive") or {}
        reply = interactive.get("button_reply") or interactive.get("list_reply") or {}
        return kind, str(reply.get("title") or reply.get("id") or "")
    if kind == "button":
        return kind, str((message.get("button") or {}).get("text") or "")
    return kind, ""
