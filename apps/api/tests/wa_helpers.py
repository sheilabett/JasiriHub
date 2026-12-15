import json
import time

from app import security
from app.models import WhatsAppAccount
from app.whatsapp.signature import sign

SECRET = "test-meta-app-secret"
URL = "/api/v1/webhooks/whatsapp"


def message_payload(phone_number_id, wa_id, text, msg_id, *, name="Jane Wanjiru", ts=None, kind="text"):
    msg = {"from": wa_id, "id": msg_id, "timestamp": str(int(ts or time.time())), "type": kind}
    if kind == "text":
        msg["text"] = {"body": text}
    else:
        msg[kind] = {"id": "media-1"}
    return {
        "object": "whatsapp_business_account",
        "entry": [
            {
                "id": "WABA1",
                "changes": [
                    {
                        "field": "messages",
                        "value": {
                            "messaging_product": "whatsapp",
                            "metadata": {
                                "display_phone_number": "254700000001",
                                "phone_number_id": phone_number_id,
                            },
                            "contacts": [{"profile": {"name": name}, "wa_id": wa_id}],
                            "messages": [msg],
                        },
                    }
                ],
            }
        ],
    }


def status_payload(phone_number_id, msg_id, status, *, error_code=None):
    st = {"id": msg_id, "status": status, "timestamp": str(int(time.time())), "recipient_id": "254711000001"}
    if error_code:
        st["errors"] = [{"code": error_code, "title": "failed"}]
    return {
        "object": "whatsapp_business_account",
        "entry": [
            {
                "id": "WABA1",
                "changes": [
                    {
                        "field": "messages",
                        "value": {
                            "messaging_product": "whatsapp",
                            "metadata": {
                                "display_phone_number": "254700000001",
                                "phone_number_id": phone_number_id,
                            },
                            "statuses": [st],
                        },
                    }
                ],
            }
        ],
    }


def post(env, body, *, secret=SECRET, signature=None, raw=None):
    raw = raw if raw is not None else json.dumps(body).encode()
    headers = {"Content-Type": "application/json"}
    sig = signature if signature is not None else sign(secret, raw)
    if sig:
        headers["X-Hub-Signature-256"] = sig
    return env.client.post(URL, content=raw, headers=headers)


def connect(env, slug, phone_number_id, token="EAAG-test-token-0123456789-abcdef"):
    """Connect a number for a tenant the way the API would (token encrypted)."""
    from app.models import Tenant

    with env.admin() as db:
        tenant = db.query(Tenant).filter_by(slug=slug).one()
        db.add(
            WhatsAppAccount(
                tenant_id=tenant.id,
                phone_number_id=phone_number_id,
                access_token_enc=security.encrypt_secret(token),
                token_hint=token[-4:],
            )
        )
        db.commit()
