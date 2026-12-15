"""Owner invitations (one-time link, email), contact details, and the password rules."""

from datetime import timedelta

import httpx
import pytest

from app import notifications
from app.config import settings
from app.models import AuditLog, User
from app.models._common import utcnow
from tests.conftest import PASSWORD
from tests.test_platform import ADMIN, NEW_PASSWORD, P, T, accept_invite


@pytest.fixture()
def admin(env):
    secret = env.platform_admin(ADMIN)
    return env.platform_headers(ADMIN, secret), secret


def _token(invite):
    return invite["url"].rsplit("/", 1)[1]


def _create_full(env, h, **extra):
    body = {
        "name": "Milo Clothing",
        "slug": "milo",
        "services": ["catalogue", "orders"],
        "owner_email": "owner@milo.example.com",
        "owner_name": "Mary Owner",
        "owner_phone": "+254 712 345 678",
        "contact_phone": "0254722111222".replace("0254", "+254", 1),
        "contact_email": "Shop@Milo.example.com",
    }
    body.update(extra)
    return env.client.post(f"{P}/tenants", headers=h, json=body)


def test_create_collects_contact_details_and_returns_a_link_not_a_password(env, admin):
    h, _ = admin
    r = _create_full(env, h)
    assert r.status_code == 201, r.text
    body = r.json()
    assert body["owner"]["phone"] == "+254712345678"  # spaces removed, international format
    invite = body["invite"]
    assert invite["url"].startswith(settings.dashboard_url.rstrip("/") + "/#/invite/")
    assert invite["email_status"] == "not_configured"  # no Resend key in tests: the link is shown instead
    assert "Mary Owner" in invite["message"] and invite["url"] in invite["message"]
    assert "password" not in r.text.lower().replace("choose your password", "")
    detail = env.client.get(f"{P}/tenants/{body['tenant']['id']}", headers=h).json()
    assert detail["contact_phone"] == "+254722111222" and detail["contact_email"] == "shop@milo.example.com"
    user = detail["users"][0]
    assert user["phone"] == "+254712345678" and user["invite_pending"] is True


def test_only_the_hash_of_the_link_is_stored(env, admin):
    h, _ = admin
    token = _token(_create_full(env, h).json()["invite"])
    with env.admin() as db:
        user = db.query(User).filter_by(email="owner@milo.example.com").one()
        assert user.invite_token_hash and token not in user.invite_token_hash
        assert user.invite_token_hash != token
        assert user.invite_expires_at is not None


def test_link_sets_the_password_once_and_works_for_sign_in(env, admin):
    h, _ = admin
    invite = _create_full(env, h).json()["invite"]
    assert accept_invite(env, invite).status_code == 204
    again = accept_invite(env, invite, "Another1Password")
    assert again.status_code == 400 and again.json()["code"] == "invalid_invite"  # single use
    login = env.client.post(f"{T}/auth/login", json={"email": "owner@milo.example.com", "password": PASSWORD})
    assert login.status_code == 200 and login.json()["must_change_password"] is False
    assert env.rows(AuditLog, action="auth.invite_accepted")
    with env.admin() as db:
        user = db.query(User).filter_by(email="owner@milo.example.com").one()
        assert user.invite_token_hash is None and user.invite_expires_at is None
        for row in db.query(AuditLog).all():
            assert _token(invite) not in str(row.after)


def test_expired_unknown_and_suspended_links_are_refused(env, admin):
    h, _ = admin
    body = _create_full(env, h).json()
    with env.admin() as db:
        db.query(User).filter_by(email="owner@milo.example.com").update(
            {"invite_expires_at": utcnow() - timedelta(minutes=1)}
        )
        db.commit()
    expired = accept_invite(env, body["invite"])
    assert expired.status_code == 400 and expired.json()["code"] == "invalid_invite"
    fake = env.client.post(f"{T}/auth/invite/accept", json={"token": "x" * 43, "new_password": PASSWORD})
    assert fake.status_code == 400

    other = _create_full(env, h, slug="zawadi", owner_email="o@zawadi.example.com").json()
    env.client.post(f"{P}/tenants/{other['tenant']['id']}/status", headers=h, json={"status": "suspended"})
    assert accept_invite(env, other["invite"]).status_code == 400


def test_resending_replaces_the_old_link_and_only_for_people_who_have_not_signed_in(env, admin):
    h, _ = admin
    body = _create_full(env, h).json()
    tid, uid = body["tenant"]["id"], body["owner"]["id"]
    r = env.client.post(f"{P}/tenants/{tid}/users/{uid}/invite", headers=h)
    assert r.status_code == 200, r.text
    new = r.json()["invite"]
    assert new["url"] != body["invite"]["url"]
    assert accept_invite(env, body["invite"]).status_code == 400  # the earlier link is dead
    assert accept_invite(env, new).status_code == 204
    env.client.post(f"{T}/auth/login", json={"email": "owner@milo.example.com", "password": PASSWORD})
    again = env.client.post(f"{P}/tenants/{tid}/users/{uid}/invite", headers=h)
    assert again.status_code == 409 and again.json()["code"] == "already_active"


@pytest.mark.parametrize("phone", ["0712345678", "abc", "+12", "712345678901234567"])
def test_phone_numbers_need_a_country_code(env, admin, phone):
    h, _ = admin
    r = _create_full(env, h, owner_phone=phone)
    assert r.status_code == 422 and r.json()["code"] == "invalid_phone"


def test_phone_is_optional(env, admin):
    h, _ = admin
    r = _create_full(env, h, owner_phone=None, contact_phone=None, contact_email=None)
    assert r.status_code == 201 and r.json()["owner"]["phone"] is None


# ---- email through Resend ---------------------------------------------------------------------
class _Reply:
    def __init__(self, status):
        self.status_code = status


def test_invite_email_contains_the_link_and_no_password(env, admin, monkeypatch):
    h, _ = admin
    sent = {}

    def fake_post(url, headers=None, json=None, timeout=None):
        sent.update(json)
        return _Reply(200)

    monkeypatch.setattr(settings, "resend_api_key", "re_test")
    monkeypatch.setattr(notifications.httpx, "post", fake_post)
    body = _create_full(env, h).json()
    assert body["invite"]["email_status"] == "sent"
    assert sent["to"] == ["owner@milo.example.com"]
    assert body["invite"]["url"] in sent["text"] and "expires in 48 hours" in sent["text"]
    assert "emporary" not in sent["text"] and PASSWORD not in sent["text"]


@pytest.mark.parametrize(
    ("reply", "expected"),
    [(_Reply(403), "rejected"), (httpx.ConnectError("down"), "failed")],
)
def test_email_problems_never_block_creating_the_business(env, admin, monkeypatch, reply, expected):
    h, _ = admin

    def fake_post(*a, **k):
        if isinstance(reply, Exception):
            raise reply
        return reply

    monkeypatch.setattr(settings, "resend_api_key", "re_test")
    monkeypatch.setattr(notifications.httpx, "post", fake_post)
    r = _create_full(env, h)
    assert r.status_code == 201
    assert r.json()["invite"]["email_status"] == expected and r.json()["invite"]["url"]


# ---- password rules -----------------------------------------------------------------------------
@pytest.mark.parametrize(
    ("password", "ok"),
    [("Abcdef", True), ("abcdef", False), ("Abcde", False), ("ABCDEF", True), ("aaaaaaA", False)],
)
def test_business_users_need_six_characters_and_a_capital(env, admin, password, ok):
    h, _ = admin
    invite = _create_full(env, h).json()["invite"]
    r = accept_invite(env, invite, password)
    assert (r.status_code == 204) is ok, r.text
    if not ok:
        assert r.status_code == 422 and r.json()["code"] == "weak_password"


def test_platform_administrators_keep_the_twelve_character_rule(env):
    env.platform_admin(ADMIN, mfa=False, must_change=True)
    body = env.platform_login(ADMIN, PASSWORD, None)
    setup = {"Authorization": f"Bearer {body['access_token']}"}
    for weak in ("Abcdef", "Abcdefgh1"):  # fine for a business owner, too short for an administrator
        r = env.client.post(
            f"{P}/auth/change-password",
            headers=setup,
            json={"current_password": PASSWORD, "new_password": weak},
        )
        assert r.status_code == 422 and r.json()["code"] == "weak_password", weak
    ok = env.client.post(
        f"{P}/auth/change-password",
        headers=setup,
        json={"current_password": PASSWORD, "new_password": NEW_PASSWORD},
    )
    assert ok.status_code == 200


def test_the_password_rule_function_itself():
    from app import security

    assert security.password_problem("Abcdef", "a@b.example.com") is None
    assert security.password_problem("Abcdef", "a@b.example.com", strict=True) is not None
    assert security.password_problem("Abcdef-Ghijkl-1", "a@b.example.com", strict=True) is None
    assert "capital" in security.password_problem("abcdefg", "a@b.example.com")
