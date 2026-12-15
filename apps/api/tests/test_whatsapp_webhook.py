import json

import pytest

from app.models import Conversation, Customer, Message, OutboxEvent, WebhookEvent
from app.whatsapp import worker
from tests.wa_helpers import URL, connect, message_payload, post, status_payload

NUM_A, NUM_B = "100000000000001", "100000000000002"


@pytest.fixture()
def two_shops(env):
    for slug, num in (("shop-a", NUM_A), ("shop-b", NUM_B)):
        env.tenant(slug)
        env.user(slug, f"owner@{slug}.example.com")
        connect(env, slug, num)
    return env


# ---- verification handshake -------------------------------------------------------------------
def test_meta_verification_handshake(env):
    ok = env.client.get(
        URL,
        params={"hub.mode": "subscribe", "hub.verify_token": "test-verify-token", "hub.challenge": "12345"},
    )
    assert ok.status_code == 200 and ok.text == "12345"
    for params in (
        {"hub.mode": "subscribe", "hub.verify_token": "wrong", "hub.challenge": "1"},
        {"hub.mode": "unsubscribe", "hub.verify_token": "test-verify-token", "hub.challenge": "1"},
        {"hub.mode": "subscribe", "hub.verify_token": "test-verify-token"},
        {},
    ):
        assert env.client.get(URL, params=params).status_code == 403


def test_verification_refuses_everything_when_no_token_is_configured(env, monkeypatch):
    from app.config import settings

    monkeypatch.setattr(settings, "meta_verify_token", "")
    assert (
        env.client.get(
            URL, params={"hub.mode": "subscribe", "hub.verify_token": "", "hub.challenge": "1"}
        ).status_code
        == 403
    )


# ---- signature --------------------------------------------------------------------------------
def test_invalid_or_missing_signature_is_rejected_and_nothing_is_stored(two_shops):
    env = two_shops
    body = message_payload(NUM_A, "254711000001", "hi", "wamid.1")
    assert post(env, body, signature="sha256=" + "0" * 64).status_code == 403
    assert post(env, body, secret="some-other-secret").status_code == 403
    assert post(env, body, signature="").status_code == 403  # header absent
    assert post(env, body, signature="md5=abc").status_code == 403
    assert env.rows(WebhookEvent) == []


def test_signature_covers_the_exact_bytes(two_shops):
    env = two_shops
    from app.whatsapp.signature import sign

    raw = json.dumps(message_payload(NUM_A, "254711000001", "hi", "wamid.1")).encode()
    signature = sign("test-meta-app-secret", raw)
    tampered = raw.replace(b'"hi"', b'"HI"')
    assert post(env, None, raw=tampered, signature=signature).status_code == 403
    assert post(env, None, raw=raw, signature=signature).status_code == 200


def test_signature_with_server_unconfigured_secret_is_always_rejected(two_shops, monkeypatch):
    from app.config import settings

    monkeypatch.setattr(settings, "meta_app_secret", "")
    assert post(two_shops, message_payload(NUM_A, "254711000001", "hi", "w1"), secret="").status_code == 403


def test_malformed_and_oversized_bodies(two_shops):
    env = two_shops
    from app.whatsapp.signature import sign

    junk = b"{not json"
    assert post(env, None, raw=junk, signature=sign("test-meta-app-secret", junk)).status_code == 400
    big = b" " * 1_000_001
    assert post(env, None, raw=big, signature=sign("test-meta-app-secret", big)).status_code == 413
    unknown_shape = {"object": "page", "entry": []}
    assert post(env, unknown_shape).status_code == 200  # acknowledged, nothing to do
    assert env.rows(WebhookEvent) == []


# ---- routing and durability ---------------------------------------------------------------------
def test_unknown_number_is_acknowledged_but_never_processed(two_shops):
    env = two_shops
    assert post(env, message_payload("999999999999", "254711000001", "hi", "wamid.x")).status_code == 200
    [event] = env.rows(WebhookEvent)
    assert event.status == "ignored" and event.tenant_id is None
    worker.run_once(env.factory)
    assert env.rows(Message) == [] and env.rows(Customer) == []


def test_messages_are_routed_to_the_owning_tenant_only(two_shops):
    env = two_shops
    post(env, message_payload(NUM_A, "254711000001", "hi", "wamid.a1"))
    post(env, message_payload(NUM_B, "254722000002", "hello", "wamid.b1"))
    worker.run_once(env.factory)

    ha, hb = env.headers("owner@shop-a.example.com"), env.headers("owner@shop-b.example.com")
    conv_a = env.client.get("/api/v1/conversations", headers=ha).json()["items"]
    conv_b = env.client.get("/api/v1/conversations", headers=hb).json()["items"]
    assert [c["customer"]["phone"] for c in conv_a] == ["+254711000001"]
    assert [c["customer"]["phone"] for c in conv_b] == ["+254722000002"]
    # tenant A cannot open tenant B's conversation by id
    assert env.client.get(f"/api/v1/conversations/{conv_b[0]['id']}", headers=ha).status_code == 404
    assert env.client.get(f"/api/v1/conversations/{conv_b[0]['id']}/messages", headers=ha).status_code == 404


def test_duplicate_deliveries_cause_exactly_one_side_effect(two_shops):
    env = two_shops
    body = message_payload(NUM_A, "254711000001", "hi", "wamid.dup")
    for _ in range(3):
        assert post(env, body).status_code == 200
    assert len(env.rows(WebhookEvent)) == 1
    worker.run_once(env.factory)
    # Meta redelivers after we already processed it
    assert post(env, body).status_code == 200
    worker.run_once(env.factory)
    assert len(env.rows(Message, direction="in")) == 1
    assert len(env.rows(Message, direction="out")) == 1
    assert len(env.rows(OutboxEvent)) == 1


def test_a_customer_message_arriving_via_two_event_ids_is_still_stored_once(two_shops):
    """Defence in depth: even if the inbox dedupe were bypassed, messages are unique per provider id."""
    env = two_shops
    post(env, message_payload(NUM_A, "254711000001", "hi", "wamid.same"))
    worker.run_once(env.factory)
    with env.admin() as db:  # simulate a replayed event with a different event row
        ev = db.query(WebhookEvent).one()
        db.add(
            WebhookEvent(
                provider_event_id="replay-1",
                event_type="message",
                phone_number_id=NUM_A,
                tenant_id=ev.tenant_id,
                payload=ev.payload,
                status="pending",
            )
        )
        db.commit()
    worker.run_once(env.factory)
    assert len(env.rows(Message, direction="in")) == 1


# ---- statuses ---------------------------------------------------------------------------------
def test_delivery_statuses_update_messages_and_never_move_backwards(two_shops):
    env = two_shops
    post(env, message_payload(NUM_A, "254711000001", "hi", "wamid.in"))
    worker.run_once(env.factory)  # processes inbound, sends the reply (dry run)
    [out] = env.rows(Message, direction="out")
    assert out.status == "sent" and out.provider_message_id.startswith("dryrun.")

    for state in ("read", "delivered"):  # out of order on purpose
        post(env, status_payload(NUM_A, out.provider_message_id, state))
        worker.run_once(env.factory)
    assert env.rows(Message, id=out.id)[0].status == "read"

    post(env, status_payload(NUM_A, out.provider_message_id, "failed", error_code=131047))
    worker.run_once(env.factory)
    failed = env.rows(Message, id=out.id)[0]
    assert failed.status == "failed" and failed.error_code == "131047"


def test_status_for_unknown_message_is_harmless(two_shops):
    env = two_shops
    post(env, status_payload(NUM_A, "wamid.never-seen", "delivered"))
    worker.run_once(env.factory)
    assert env.rows(WebhookEvent)[0].status == "processed"


# ---- logs -------------------------------------------------------------------------------------
def test_logs_never_contain_message_text_numbers_or_tokens(two_shops, caplog):
    env = two_shops
    caplog.set_level("DEBUG")
    post(env, message_payload(NUM_A, "254711000001", "my secret order text", "wamid.log"))
    worker.run_once(env.factory)
    post(env, message_payload(NUM_A, "254711000001", "x", "wamid.bad"), secret="nope")
    text = caplog.text
    for forbidden in ("my secret order text", "254711000001", "EAAG-test-token", "test-meta-app-secret"):
        assert forbidden not in text


def test_conversation_rows_exist_after_processing(two_shops):
    env = two_shops
    post(env, message_payload(NUM_A, "254711000001", "hi", "wamid.c1"))
    worker.run_once(env.factory)
    [customer] = env.rows(Customer)
    assert customer.phone_e164 == "+254711000001" and customer.display_name == "Jane Wanjiru"
    [conv] = env.rows(Conversation)
    assert conv.status == "bot" and conv.last_customer_message_at is not None


def test_oversized_declared_body_is_refused_before_reading(two_shops):
    r = two_shops.client.post(
        URL, content=b"{}", headers={"Content-Length": "2000000", "Content-Type": "application/json"}
    )
    assert r.status_code in (400, 413)
