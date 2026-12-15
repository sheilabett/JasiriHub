import pytest

from app.models import AuditLog
from app.routers import business

API = "/api/v1"


@pytest.fixture()
def shop(env, monkeypatch):
    alerts = []
    monkeypatch.setattr(business, "send_platform_alert", lambda subject, text: alerts.append((subject, text)))
    env.tenant("shop-a")
    env.user("shop-a", "owner@a.example.com")
    return env, env.headers("owner@a.example.com"), alerts


def test_profile_update_is_audited_and_validated(shop):
    env, h, _ = shop
    r = env.client.patch(
        f"{API}/business/profile",
        headers=h,
        json={"business_hours": "Mon-Sat 9-6", "default_language": "sw", "contact_email": "hi@a.example.com"},
    )
    assert r.status_code == 200 and r.json()["default_language"] == "sw"
    assert (
        env.client.patch(f"{API}/business/profile", headers=h, json={"default_language": "fr"}).status_code
        == 422
    )
    assert env.client.patch(f"{API}/business/profile", headers=h, json={"slug": "hijack"}).status_code == 422
    assert (
        env.client.patch(f"{API}/business/profile", headers=h, json={"status": "suspended"}).status_code
        == 422
    )
    assert (
        env.client.patch(
            f"{API}/business/profile", headers=h, json={"reservation_window_hours": 0}
        ).status_code
        == 422
    )
    log = [a for a in env.rows(AuditLog) if a.action == "profile.update"]
    assert log and log[0].after["default_language"] == "sw"


@pytest.mark.parametrize(
    ("type_", "details", "ok"),
    [
        ("mpesa_paybill", {"paybill_number": "247247", "account_format": "Order number"}, True),
        ("mpesa_paybill", {"paybill_number": "12", "account_format": "x"}, False),
        ("mpesa_paybill", {"account_format": "x"}, False),
        ("mpesa_till", {"till_number": "5123456"}, True),
        ("mpesa_till", {"till_number": "abc"}, False),
        ("mpesa_send_money", {"phone": "+254713749882", "registered_name": "Jane Doe"}, True),
        (
            "bank_transfer",
            {"bank": "Equity", "account_name": "Shop Ltd", "account_number": "0123456789"},
            True,
        ),
        ("bank_transfer", {"bank": "Equity"}, False),
        ("cash_on_delivery", {}, True),
        ("pay_on_pickup", {}, True),
    ],
)
def test_payment_method_details_are_validated_per_type(shop, type_, details, ok):
    env, h, _ = shop
    r = env.client.post(
        f"{API}/business/payment-methods",
        headers=h,
        json={"type": type_, "label": "Test", "details": details},
    )
    assert r.status_code == (201 if ok else 422), r.text


def test_unknown_payment_type_and_oversized_details_rejected(shop):
    env, h, _ = shop
    assert (
        env.client.post(
            f"{API}/business/payment-methods", headers=h, json={"type": "bitcoin", "label": "x"}
        ).status_code
        == 422
    )
    assert (
        env.client.post(
            f"{API}/business/payment-methods",
            headers=h,
            json={"type": "other", "label": "x", "details": {"note": "x" * 500}},
        ).status_code
        == 422
    )


def test_payout_detail_change_is_audited_and_alerts_the_platform_admin(shop):
    env, h, alerts = shop
    pm = env.client.post(
        f"{API}/business/payment-methods",
        headers=h,
        json={
            "type": "mpesa_till",
            "label": "Till",
            "details": {"till_number": "111111"},
            "instructions_en": "Pay to till 111111",
            "instructions_sw": "Lipa till 111111",
        },
    ).json()
    assert len(alerts) == 1 and "added" in alerts[0][0].lower()

    # changing wording is a normal update: no alert
    env.client.patch(
        f"{API}/business/payment-methods/{pm['id']}", headers=h, json={"instructions_en": "Pay at till"}
    )
    assert len(alerts) == 1

    # redirecting the money is a payout change: audited distinctly and alerted
    r = env.client.patch(
        f"{API}/business/payment-methods/{pm['id']}", headers=h, json={"details": {"till_number": "999999"}}
    )
    assert r.status_code == 200
    assert len(alerts) == 2 and "PAYOUT" in alerts[1][0]
    log = [a for a in env.rows(AuditLog) if a.action == "payment_method.payout_change"]
    assert (
        log
        and log[0].before["details"]["till_number"] == "111111"
        and log[0].after["details"]["till_number"] == "999999"
    )


def test_payment_method_type_cannot_be_changed_after_creation(shop):
    env, h, _ = shop
    pm = env.client.post(
        f"{API}/business/payment-methods", headers=h, json={"type": "cash_on_delivery", "label": "COD"}
    ).json()
    r = env.client.patch(f"{API}/business/payment-methods/{pm['id']}", headers=h, json={"type": "mpesa_till"})
    assert r.status_code == 422


def test_faq_crud_in_both_languages(shop):
    env, h, _ = shop
    en = env.client.post(
        f"{API}/business/faqs",
        headers=h,
        json={"language": "en", "question": "Do you deliver?", "answer": "Yes, within Nairobi."},
    ).json()
    env.client.post(
        f"{API}/business/faqs",
        headers=h,
        json={"language": "sw", "question": "Mnaleta?", "answer": "Ndio, ndani ya Nairobi."},
    )
    assert len(env.client.get(f"{API}/business/faqs", headers=h).json()) == 2
    assert [f["language"] for f in env.client.get(f"{API}/business/faqs?language=sw", headers=h).json()] == [
        "sw"
    ]
    env.client.patch(f"{API}/business/faqs/{en['id']}", headers=h, json={"answer": "Yes, countrywide."})
    assert env.client.delete(f"{API}/business/faqs/{en['id']}", headers=h).status_code == 204
    assert env.client.delete(f"{API}/business/faqs/{en['id']}", headers=h).status_code == 404
    actions = {a.action for a in env.rows(AuditLog)}
    assert {"faq.create", "faq.update", "faq.delete"} <= actions


def test_delivery_zones_and_locations(shop):
    env, h, _ = shop
    z = env.client.post(
        f"{API}/business/delivery-zones", headers=h, json={"name": "CBD", "fee": "150"}
    ).json()
    assert z["fee"] == "150.00"
    assert (
        env.client.post(
            f"{API}/business/delivery-zones", headers=h, json={"name": "x", "fee": "-5"}
        ).status_code
        == 422
    )
    env.client.patch(
        f"{API}/business/delivery-zones/{z['id']}", headers=h, json={"fee": "200", "active": False}
    )
    assert env.client.get(f"{API}/business/delivery-zones", headers=h).json()[0]["fee"] == "200.00"
    loc = env.client.post(
        f"{API}/business/locations",
        headers=h,
        json={"name": "Main shop", "address": "Moi Avenue", "hours": "9-6"},
    )
    assert loc.status_code == 201


def test_audit_log_listing_is_owner_only_paginated_and_filterable(shop):
    env, h, _ = shop
    for i in range(4):
        env.client.post(
            f"{API}/business/faqs", headers=h, json={"language": "en", "question": f"Q{i}", "answer": "A"}
        )
    page = env.client.get(f"{API}/business/audit-logs?limit=2&action=faq.create", headers=h).json()
    assert len(page["items"]) == 2 and page["next_cursor"]
    rest = env.client.get(
        f"{API}/business/audit-logs?limit=10&action=faq.create&cursor={page['next_cursor']}", headers=h
    ).json()
    assert len(rest["items"]) == 2 and rest["next_cursor"] is None


def test_errors_use_problem_details_with_request_id(shop):
    env, h, _ = shop
    r = env.client.post(
        f"{API}/products",
        headers=h,
        json={"name": ""},
    )
    body = r.json()
    assert (
        r.status_code == 422 and body["code"] == "validation_error" and body["errors"][0]["field"] == "name"
    )
    assert r.headers["x-request-id"] == body["request_id"]
    custom = env.client.get(f"{API}/products", headers={**h, "X-Request-ID": "trace-1234567890"})
    assert custom.headers["x-request-id"] == "trace-1234567890"
