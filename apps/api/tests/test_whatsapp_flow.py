from datetime import UTC, datetime, timedelta

import pytest

from app.models import (
    AuditLog,
    Conversation,
    Customer,
    Message,
    OutboxEvent,
    WebhookEvent,
    WhatsAppAccount,
)
from app.whatsapp import worker
from app.whatsapp.client import _dry_run
from tests.wa_helpers import connect, message_payload, post

NUM = "100000000000001"
PHONE = "254711000001"
API = "/api/v1"
_n = iter(range(10_000))


def say(env, text, *, num=NUM, phone=PHONE, **kw):
    post(env, message_payload(num, phone, text, f"wamid.{next(_n)}", **kw))
    worker.run_once(env.factory)


def last_reply(env):
    rows = [m for m in env.rows(Message, direction="out")]
    return max(rows, key=lambda m: m.created_at).body if rows else None


@pytest.fixture()
def shop(env):
    env.tenant("shop-a")
    env.user("shop-a", "owner@a.example.com")
    env.user("shop-a", "staff@a.example.com", role="staff")
    env.user("shop-a", "viewer@a.example.com", role="read_only")
    connect(env, "shop-a", NUM)
    h = env.headers("owner@a.example.com")
    p = env.client.post(f"{API}/products", headers=h, json={"name": "Black jeans"}).json()
    env.client.post(
        f"{API}/products/{p['id']}/variants",
        headers=h,
        json={"size": "32", "price": "2500", "initial_stock": 3},
    )
    env.client.post(
        f"{API}/products/{p['id']}/variants",
        headers=h,
        json={"size": "34", "price": "2700", "initial_stock": 0},
    )
    sold_out = env.client.post(f"{API}/products", headers=h, json={"name": "Red dress"}).json()
    env.client.post(
        f"{API}/products/{sold_out['id']}/variants", headers=h, json={"size": "M", "price": "3200.50"}
    )
    env.client.post(
        f"{API}/business/payment-methods",
        headers=h,
        json={
            "type": "mpesa_till",
            "label": "M-PESA Till",
            "details": {"till_number": "123456"},
            "instructions_en": "Pay to Till 123456 then send the code",
            "instructions_sw": "Lipa Till 123456",
        },
    )
    env.client.post(f"{API}/business/delivery-zones", headers=h, json={"name": "Nairobi CBD", "fee": "200"})
    env.client.post(
        f"{API}/business/locations",
        headers=h,
        json={"name": "Main shop", "address": "Moi Avenue", "hours": "9-6"},
    )
    env.client.post(
        f"{API}/business/faqs",
        headers=h,
        json={
            "language": "en",
            "question": "Do you accept returns?",
            "answer": "Returns within 7 days with receipt.",
        },
    )
    env.client.post(
        f"{API}/business/faqs",
        headers=h,
        json={
            "language": "sw",
            "question": "Mnakubali kurudisha bidhaa?",
            "answer": "Ndio, ndani ya siku 7.",
        },
    )
    return env


def test_greeting_returns_the_menu_with_every_granted_service(shop):
    say(shop, "Hi")
    body = last_reply(shop)
    assert "Welcome to Shop A" in body
    for line in ("1. Products and prices", "2. Delivery and pickup", "3. How to pay", "4. Talk to a person"):
        assert line in body


def test_menu_numbers_map_to_real_tenant_data_only(shop):
    say(shop, "menu")
    say(shop, "1")
    products = last_reply(shop)
    assert "Black jeans: from KES 2,500 (in stock, sizes 32)" in products  # size 34 has 0 stock
    assert "Red dress: from KES 3,200.50 (currently out of stock)" in products
    say(shop, "2")
    delivery = last_reply(shop)
    assert "Nairobi CBD: KES 200" in delivery and "Main shop, Moi Avenue (9-6)" in delivery
    say(shop, "3")
    assert "Pay to Till 123456 then send the code" in last_reply(shop)


def test_nothing_is_invented_when_data_is_missing(env):
    env.tenant("bare")
    env.user("bare", "o@bare.example.com")
    connect(env, "bare", "100000000000009")
    say(env, "menu", num="100000000000009")
    say(env, "1", num="100000000000009")
    assert "not available" in last_reply(env)
    say(env, "2", num="100000000000009")
    assert "KES" not in last_reply(env)
    say(env, "3", num="100000000000009")
    assert "Talk to a person" in last_reply(env)


def test_keywords_and_faq_matching_in_english(shop):
    say(shop, "what are your prices")
    assert "Black jeans" in last_reply(shop)
    say(shop, "how do I pay")
    assert "Till 123456" in last_reply(shop)
    say(shop, "do you accept returns")
    assert last_reply(shop) == "Returns within 7 days with receipt."


def test_swahili_is_detected_and_answered_in_swahili(shop):
    say(shop, "Habari")
    assert "Karibu Shop A" in last_reply(shop)
    say(shop, "naomba kujua malipo")
    assert "Lipa Till 123456" in last_reply(shop)
    say(shop, "Mnakubali kurudisha bidhaa")
    assert last_reply(shop) == "Ndio, ndani ya siku 7."
    assert shop.rows(Customer)[0].language == "sw"


def test_unknown_questions_get_a_menu_hint_then_a_human(shop):
    say(shop, "blah blah quantum")
    assert "MENU" in last_reply(shop)
    assert shop.rows(Conversation)[0].status == "bot"
    say(shop, "still nonsense xyz")
    assert "asked our team" in last_reply(shop)
    assert shop.rows(Conversation)[0].status == "handover"


def test_services_not_granted_are_never_offered_or_answered(env):
    env.tenant("shop-a", services=("whatsapp_ai",))
    env.user("shop-a", "owner@a.example.com")
    connect(env, "shop-a", NUM)
    say(env, "hi")
    menu = last_reply(env)
    assert "Products" not in menu and "Delivery" not in menu and "pay" not in menu.lower()
    assert "1. Talk to a person" in menu
    say(env, "what are your prices")
    assert "KES" not in last_reply(env) and "from" not in last_reply(env)


def test_tenant_without_whatsapp_service_gets_no_replies(env):
    env.tenant("shop-a", services=("catalogue",))
    connect(env, "shop-a", NUM)
    say(env, "hi")
    assert env.rows(Message) == [] and env.rows(WebhookEvent)[0].status == "ignored"


def test_human_handover_silences_the_assistant_until_released(shop):
    say(shop, "I want to talk to a person")
    assert shop.rows(Conversation)[0].status == "handover"
    replies = len(shop.rows(Message, direction="out"))
    say(shop, "hello are you there")
    assert len(shop.rows(Message, direction="out")) == replies  # bot stays quiet
    assert any(m.body == "hello are you there" for m in shop.rows(Message, direction="in"))  # but we keep it

    conv = shop.rows(Conversation)[0]
    staff = shop.headers("staff@a.example.com")
    assert (
        shop.client.post(f"{API}/conversations/{conv.id}/handover/release", headers=staff).status_code == 200
    )
    say(shop, "menu")
    assert "Welcome" in last_reply(shop)


def test_staff_can_reply_and_the_customer_gets_it(shop):
    say(shop, "hi")
    conv = shop.rows(Conversation)[0]
    staff = shop.headers("staff@a.example.com")
    r = shop.client.post(
        f"{API}/conversations/{conv.id}/messages", headers=staff, json={"body": "Hi, Sheila here"}
    )
    assert r.status_code == 201
    worker.run_once(shop.factory)
    assert ("+254711000001", "Hi, Sheila here") in _dry_run.sent
    sent = [m for m in shop.rows(Message, direction="out") if m.sender == "staff"]
    assert sent and sent[0].status == "sent" and sent[0].actor_user_id
    assert shop.rows(Conversation)[0].status == "handover"  # staff speaking stops the bot
    log = [a for a in shop.rows(AuditLog) if a.action == "conversation.staff_reply"]
    assert log and "Sheila here" not in str(log[0].after) + str(log[0].before)


def test_read_only_users_cannot_reply_or_take_over(shop):
    say(shop, "hi")
    conv = shop.rows(Conversation)[0]
    viewer = shop.headers("viewer@a.example.com")
    assert (
        shop.client.post(
            f"{API}/conversations/{conv.id}/messages", headers=viewer, json={"body": "x"}
        ).status_code
        == 403
    )
    assert shop.client.post(f"{API}/conversations/{conv.id}/handover", headers=viewer).status_code == 403
    assert shop.client.get(f"{API}/conversations/{conv.id}/messages", headers=viewer).status_code == 200


def test_opt_out_stops_messages_and_start_resumes(shop):
    say(shop, "STOP")
    assert "unsubscribed" in last_reply(shop)
    count = len(shop.rows(Message, direction="out"))
    say(shop, "menu")
    say(shop, "prices")
    assert len(shop.rows(Message, direction="out")) == count  # silence
    conv = shop.rows(Conversation)[0]
    staff = shop.headers("staff@a.example.com")
    blocked = shop.client.post(
        f"{API}/conversations/{conv.id}/messages", headers=staff, json={"body": "hello"}
    )
    assert blocked.status_code == 409 and blocked.json()["code"] == "customer_opted_out"
    say(shop, "START")
    assert "Welcome back" in last_reply(shop)
    say(shop, "menu")
    assert "Welcome to" in last_reply(shop)


def test_media_messages_get_a_polite_human_handover(shop):
    post(shop, message_payload(NUM, PHONE, "", "wamid.media", kind="image"))
    worker.run_once(shop.factory)
    assert shop.rows(Conversation)[0].status == "handover"
    assert "team" in last_reply(shop)


# ---- 24 hour service window -------------------------------------------------------------------
def _age_conversation(env, hours):
    with env.admin() as db:
        conv = db.query(Conversation).one()
        conv.last_customer_message_at = datetime.now(UTC) - timedelta(hours=hours)
        db.commit()
        return conv.id


def test_staff_reply_outside_the_24h_window_is_refused_up_front(shop):
    say(shop, "hi")
    cid = _age_conversation(shop, 30)
    r = shop.client.post(
        f"{API}/conversations/{cid}/messages",
        headers=shop.headers("staff@a.example.com"),
        json={"body": "late reply"},
    )
    assert r.status_code == 409 and r.json()["code"] == "outside_service_window"


def test_queued_message_is_blocked_if_the_window_closes_before_sending(shop):
    say(shop, "hi")
    conv = shop.rows(Conversation)[0]
    shop.client.post(
        f"{API}/conversations/{conv.id}/messages",
        headers=shop.headers("staff@a.example.com"),
        json={"body": "reply"},
    )
    _age_conversation(shop, 30)
    worker.run_once(shop.factory)
    out = [m for m in shop.rows(Message, sender="staff")][0]
    assert out.status == "blocked" and out.error_code == "outside_service_window"
    assert shop.rows(OutboxEvent, message_id=out.id)[0].status == "blocked"
    assert ("+254711000001", "reply") not in _dry_run.sent


# ---- connecting a number ----------------------------------------------------------------------
def test_owner_connects_a_number_token_is_encrypted_and_never_returned(env):
    env.tenant("shop-a")
    env.user("shop-a", "owner@a.example.com")
    env.user("shop-a", "staff@a.example.com", role="staff")
    h = env.headers("owner@a.example.com")
    token = "EAAG-super-secret-token-ABCDEFGH1234"
    body = {
        "phone_number_id": NUM,
        "waba_id": "555555",
        "display_number": "+254700000001",
        "access_token": token,
    }
    r = env.client.put(f"{API}/business/whatsapp-account", headers=h, json=body)
    assert r.status_code == 200 and r.json()["connected"] and r.json()["token_hint"] == "…1234"
    assert token not in r.text
    assert token not in env.client.get(f"{API}/business/whatsapp-account", headers=h).text

    stored = env.rows(WhatsAppAccount)[0]
    assert token not in stored.access_token_enc and stored.access_token_enc.startswith("gAAAA")
    assert (
        env.client.put(
            f"{API}/business/whatsapp-account", headers=env.headers("staff@a.example.com"), json=body
        ).status_code
        == 403
    )
    audit = " ".join(str(a.after) for a in env.rows(AuditLog) if a.action == "whatsapp.connect")
    assert token not in audit


def test_a_number_cannot_belong_to_two_businesses(env):
    for slug in ("shop-a", "shop-b"):
        env.tenant(slug)
        env.user(slug, f"owner@{slug}.example.com")
    body = {"phone_number_id": NUM, "access_token": "EAAG-token-0123456789-abcdefghij"}
    assert (
        env.client.put(
            f"{API}/business/whatsapp-account", headers=env.headers("owner@shop-a.example.com"), json=body
        ).status_code
        == 200
    )
    r = env.client.put(
        f"{API}/business/whatsapp-account", headers=env.headers("owner@shop-b.example.com"), json=body
    )
    assert r.status_code == 409 and r.json()["code"] == "number_in_use"


def test_disconnecting_stops_routing_and_sending(shop):
    h = shop.headers("owner@a.example.com")
    assert shop.client.delete(f"{API}/business/whatsapp-account", headers=h).status_code == 204
    post(shop, message_payload(NUM, PHONE, "hi", "wamid.after"))
    assert shop.rows(WebhookEvent)[-1].status == "ignored"


def test_connect_validates_input(env):
    env.tenant("shop-a")
    env.user("shop-a", "owner@a.example.com")
    h = env.headers("owner@a.example.com")
    for bad in (
        {"phone_number_id": "abc", "access_token": "x" * 30},
        {"phone_number_id": NUM, "access_token": "short"},
        {"phone_number_id": NUM, "access_token": "x" * 30, "tenant_id": "other"},
    ):
        assert env.client.put(f"{API}/business/whatsapp-account", headers=h, json=bad).status_code == 422
