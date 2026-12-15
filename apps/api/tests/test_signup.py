"""Self-serve signup: pending until approved, no operating while pending, services on approval, 1-day trial."""

from datetime import timedelta

import pytest

from app.config import settings
from app.models import AuditLog, Tenant, TenantService, User
from app.models._common import utcnow
from app.routers.signup import signup_limiter
from tests.conftest import PASSWORD
from tests.test_platform import ADMIN, P, T

S = "/api/v1/signup"


@pytest.fixture(autouse=True)
def _fresh_limiter():
    signup_limiter.reset()
    yield
    signup_limiter.reset()


@pytest.fixture()
def admin(env):
    secret = env.platform_admin(ADMIN)
    return env.platform_headers(ADMIN, secret)


def _body(**extra):
    body = {
        "business_name": "Mama Njeri Fashions",
        "owner_name": "Njeri Wanjiru",
        "owner_email": "njeri@fashions.example.com",
        "owner_phone": "+254 712 345 678",
        "password": PASSWORD,
        "plan": "premium",
        "mode": "trial",
    }
    body.update(extra)
    return body


def _signup(env, **extra):
    return env.client.post(S, json=_body(**extra))


def _signin(env, email="njeri@fashions.example.com", password=PASSWORD):
    r = env.client.post(f"{T}/auth/login", json={"email": email, "password": password})
    assert r.status_code == 200, r.text
    return r.json(), {"Authorization": f"Bearer {r.json()['access_token']}"}


def _tenant(env, name="Mama Njeri Fashions"):
    with env.admin() as db:
        return db.query(Tenant).filter_by(name=name).one()


# ---- the public page ----------------------------------------------------------------------------
def test_plans_are_standard_and_premium_only(env, monkeypatch):
    monkeypatch.setattr(settings, "plan_standard_price", "KES 1,000 / month")
    monkeypatch.setattr(settings, "signup_payment_instructions", "Pay to till 123456")
    body = env.client.get(f"{S}/plans").json()
    assert [p["key"] for p in body["plans"]] == ["standard", "premium"]
    standard, premium = body["plans"]
    assert standard["services"] == ["Catalogue and inventory", "WhatsApp AI assistant"]
    assert "Orders and fulfilment" in premium["services"]
    assert standard["price"] == "KES 1,000 / month"
    assert body["payment_instructions"] == "Pay to till 123456" and body["trial_hours"] == 24


def test_signup_creates_a_pending_business_with_no_services(env):
    r = _signup(env)
    assert r.status_code == 201 and r.json()["status"] == "pending"
    tenant = _tenant(env)
    assert tenant.status == "pending" and tenant.plan == "premium" and tenant.billing_mode == "trial"
    assert tenant.contact_phone == "+254712345678"
    with env.admin() as db:
        assert db.query(TenantService).filter_by(tenant_id=tenant.id).count() == 0
        user = db.query(User).filter_by(email="njeri@fashions.example.com").one()
        assert user.must_change_password is False and user.phone_e164 == "+254712345678"
    assert env.rows(AuditLog, action="signup.created")


def test_signup_validation(env, monkeypatch):
    monkeypatch.setattr(settings, "signup_ip_limit", 100)  # many deliberate bad requests from one address
    assert _signup(env, plan="platinum").json()["code"] == "invalid_plan"
    assert _signup(env, mode="free").json()["code"] == "invalid_mode"
    assert _signup(env, mode="paid").json()["code"] == "payment_reference_required"
    weak = _signup(env, password="abcdef")
    assert weak.status_code == 422 and weak.json()["code"] == "weak_password"
    assert _signup(env, owner_phone="0712345678").json()["code"] == "invalid_phone"
    assert _signup(env, owner_email="nope").status_code == 422
    assert env.client.post(S, json={**_body(), "surprise": 1}).status_code == 422
    assert _signup(env).status_code == 201
    again = _signup(env, business_name="Another Shop")
    assert again.status_code == 409 and again.json()["code"] == "email_taken"


def test_two_businesses_with_the_same_name_get_different_addresses(env):
    assert _signup(env).status_code == 201
    assert _signup(env, owner_email="other@fashions.example.com").status_code == 201
    with env.admin() as db:
        slugs = [t.slug for t in db.query(Tenant).all()]
    assert len(set(slugs)) == 2


def test_signup_is_rate_limited_and_a_filled_honeypot_stores_nothing(env, monkeypatch):
    monkeypatch.setattr(settings, "signup_ip_limit", 2)
    assert _signup(env, website="http://spam.example").status_code == 201  # looks successful to the bot
    with env.admin() as db:
        assert db.query(Tenant).count() == 0
    signup_limiter.reset()
    assert _signup(env).status_code == 201
    assert _signup(env, owner_email="b@fashions.example.com").status_code == 201
    blocked = _signup(env, owner_email="c@fashions.example.com")
    assert blocked.status_code == 429 and "Retry-After" in blocked.headers


# ---- pending: may sign in, may not operate -------------------------------------------------------
def test_a_pending_business_can_sign_in_but_cannot_do_anything(env):
    _signup(env)
    profile, h = _signin(env)
    assert profile["subscription"]["restriction"] == "pending" and profile["services"] == []
    assert env.client.get(f"{T}/auth/me", headers=h).status_code == 200  # signing in and looking is allowed
    for method, path in [
        ("get", "/products"),
        ("post", "/products"),
        ("get", "/business/profile"),
        ("get", "/business/users"),
        ("get", "/conversations"),
        ("get", "/business/payment-methods"),
        ("get", "/business/faqs"),
    ]:
        r = getattr(env.client, method)(f"{T}{path}", headers=h, **({"json": {}} if method == "post" else {}))
        assert r.status_code == 403 and r.json()["code"] == "account_pending", path


def test_a_pending_owner_can_add_the_payment_reference_only_while_pending(env):
    _signup(env, mode="trial")
    _, h = _signin(env)
    r = env.client.put(
        f"{T}/business/subscription/payment-reference", headers=h, json={"payment_reference": "QWE123XYZ"}
    )
    assert r.status_code == 200 and r.json()["payment_reference_on_file"] is True
    assert (
        env.client.put(
            f"{T}/business/subscription/payment-reference", headers=h, json={"payment_reference": "ab"}
        ).status_code
        == 422
    )
    # only a reference for the administrator to check: the business cannot mark itself as paid
    assert _tenant(env).billing_mode == "trial" and _tenant(env).payment_reference == "QWE123XYZ"
    assert _tenant(env).payment_confirmed_at is None
    for row in env.rows(AuditLog, action="business.payment_reference_added"):
        assert "QWE123XYZ" not in str(row.after) and "QWE123XYZ" not in str(row.before)


# ---- the administrator decides -------------------------------------------------------------------
def test_pending_businesses_appear_in_the_console_with_their_choices(env, admin):
    _signup(env, mode="paid", payment_reference="MPESA-77")
    listing = env.client.get(f"{P}/tenants?status=pending", headers=admin).json()["items"]
    assert [t["name"] for t in listing] == ["Mama Njeri Fashions"]
    assert listing[0]["plan"] == "premium" and listing[0]["restriction"] == "pending"
    detail = env.client.get(f"{P}/tenants/{listing[0]['id']}", headers=admin).json()
    assert detail["payment_reference"] == "MPESA-77" and detail["billing_mode"] == "paid"
    assert env.client.get(f"{P}/tenants?status=active", headers=admin).json()["items"] == []
    assert env.client.get(f"{P}/tenants?status=bogus", headers=admin).status_code == 422


def test_approving_a_paid_business_switches_on_its_plan_services(env, admin):
    _signup(env, plan="standard", mode="paid", payment_reference="MPESA-77")
    tid = _tenant(env).id
    r = env.client.post(f"{P}/tenants/{tid}/approve", headers=admin)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["status"] == "active" and body["services"] == ["catalogue", "whatsapp_ai"]
    assert body["payment_confirmed_at"] and body["trial_ends_at"] is None and body["restriction"] is None
    _, h = _signin(env)
    assert env.client.get(f"{T}/products", headers=h).status_code == 200
    orders = env.client.get(f"{T}/business/payment-methods", headers=h)  # Standard has no Orders service
    assert orders.status_code == 403 and orders.json()["code"] == "service_not_enabled"
    assert env.rows(AuditLog, action="platform.approve_business")


def test_premium_approval_includes_orders(env, admin):
    _signup(env, plan="premium", mode="paid", payment_reference="MPESA-78")
    body = env.client.post(f"{P}/tenants/{_tenant(env).id}/approve", headers=admin).json()
    assert body["services"] == ["catalogue", "orders", "whatsapp_ai"]


def test_a_paid_signup_without_a_reference_cannot_be_approved(env, admin):
    _signup(env, mode="trial")
    # switch to paid with no reference, as an administrator could by mistake
    with env.admin() as db:
        db.query(Tenant).update({"billing_mode": "paid"})
        db.commit()
    r = env.client.post(f"{P}/tenants/{_tenant(env).id}/approve", headers=admin)
    assert r.status_code == 409 and r.json()["code"] == "payment_reference_missing"
    assert _tenant(env).status == "pending"


def test_approval_only_works_once_and_only_on_pending_businesses(env, admin):
    _signup(env)
    tid = _tenant(env).id
    assert env.client.post(f"{P}/tenants/{tid}/approve", headers=admin).status_code == 200
    again = env.client.post(f"{P}/tenants/{tid}/approve", headers=admin)
    assert again.status_code == 409 and again.json()["code"] == "not_pending"
    assert env.client.post(f"{P}/tenants/missing/approve", headers=admin).status_code == 404


def test_the_generic_status_switch_cannot_skip_approval(env, admin):
    _signup(env)
    r = env.client.post(f"{P}/tenants/{_tenant(env).id}/status", headers=admin, json={"status": "active"})
    assert r.status_code == 409 and r.json()["code"] == "use_approval"
    assert _tenant(env).status == "pending"


def test_rejecting_signs_the_owner_out_and_blocks_sign_in(env, admin):
    _signup(env)
    _, h = _signin(env)
    tid = _tenant(env).id
    r = env.client.post(
        f"{P}/tenants/{tid}/reject", headers=admin, json={"reason": "Could not verify the business"}
    )
    assert r.status_code == 200 and r.json()["status"] == "rejected"
    assert r.json()["rejected_reason"] == "Could not verify the business"
    assert env.client.get(f"{T}/auth/me", headers=h).status_code in (401, 403)
    blocked = env.client.post(
        f"{T}/auth/login", json={"email": "njeri@fashions.example.com", "password": PASSWORD}
    )
    assert blocked.status_code in (401, 403)
    assert env.client.post(f"{P}/tenants/{tid}/approve", headers=admin).json()["code"] == "not_pending"


# ---- the 1-day trial -----------------------------------------------------------------------------
def test_a_trial_starts_at_approval_and_lasts_the_configured_time(env, admin):
    _signup(env, mode="trial")
    assert _tenant(env).trial_ends_at is None  # the clock does not run while waiting for approval
    before = utcnow()
    body = env.client.post(f"{P}/tenants/{_tenant(env).id}/approve", headers=admin).json()
    ends = _tenant(env).trial_ends_at
    ends = ends if ends.tzinfo else ends.replace(tzinfo=before.tzinfo)
    assert timedelta(hours=23, minutes=59) < ends - before < timedelta(hours=24, minutes=1)
    assert body["payment_confirmed_at"] is None and body["restriction"] is None
    _, h = _signin(env)
    assert env.client.get(f"{T}/products", headers=h).status_code == 200


def test_an_expired_trial_can_sign_in_but_not_operate_until_payment_is_confirmed(env, admin):
    _signup(env, mode="trial")
    tid = _tenant(env).id
    env.client.post(f"{P}/tenants/{tid}/approve", headers=admin)
    _, h = _signin(env)
    with env.admin() as db:
        db.query(Tenant).update({"trial_ends_at": utcnow() - timedelta(minutes=1)})
        db.commit()
    expired = env.client.get(f"{T}/products", headers=h)
    assert expired.status_code == 403 and expired.json()["code"] == "trial_expired"
    me = env.client.get(f"{T}/auth/me", headers=h)
    assert me.status_code == 200 and me.json()["subscription"]["restriction"] == "trial_expired"
    listing = env.client.get(f"{P}/tenants?status=active", headers=admin).json()["items"]
    assert listing[0]["restriction"] == "trial_expired"

    paid = env.client.post(
        f"{P}/tenants/{tid}/confirm-payment", headers=admin, json={"payment_reference": "MPESA-99"}
    )
    assert (
        paid.status_code == 200
        and paid.json()["billing_mode"] == "paid"
        and paid.json()["restriction"] is None
    )
    assert env.client.get(f"{T}/products", headers=h).status_code == 200
    assert env.rows(AuditLog, action="platform.confirm_payment")


def test_confirming_payment_needs_an_active_business(env, admin):
    _signup(env)
    r = env.client.post(f"{P}/tenants/{_tenant(env).id}/confirm-payment", headers=admin, json={})
    assert r.status_code == 409 and r.json()["code"] == "not_active"


def test_existing_businesses_are_unaffected(env):
    env.tenant("legacy")
    env.user("legacy", "owner@legacy.example.com")
    with env.admin() as db:
        assert db.query(Tenant).filter_by(slug="legacy").one().restriction() is None
    profile, h = _signin(env, "owner@legacy.example.com")
    assert profile["subscription"]["restriction"] is None
    assert env.client.get(f"{T}/products", headers=h).status_code == 200


def test_console_endpoints_need_a_full_administrator_session(env):
    _signup(env)
    tid = _tenant(env).id
    for path in ("approve", "reject", "confirm-payment"):
        assert env.client.post(f"{P}/tenants/{tid}/{path}", json={}).status_code == 401
