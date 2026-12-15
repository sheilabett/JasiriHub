"""The platform-administrator web console: who can use it, what it can do, and what it must never allow."""

import pyotp
import pytest
from sqlalchemy import text

from app import cli
from app.config import settings
from app.db import get_platform_db
from app.main import app
from app.models import AuditLog, PlatformAdmin, Tenant, TenantService, User
from tests.conftest import PASSWORD

P = "/api/v1/platform"
T = "/api/v1"
ADMIN = "admin@jasiri.example.com"
NEW_PASSWORD = "-".join(["Fresh", "Lantern", "Passphrase", "42"])
WRONG_PASSWORD = "-".join(["not", "the", "password", "1"])


@pytest.fixture()
def admin(env):
    """A fully set-up platform administrator; returns (headers, totp_secret)."""
    secret = env.platform_admin(ADMIN)
    return env.platform_headers(ADMIN, secret), secret


def accept_invite(env, invite, password=PASSWORD):
    """Open the invitation link and choose a password, like the owner's browser does."""
    token = invite["url"].rsplit("/", 1)[1]
    return env.client.post(f"{T}/auth/invite/accept", json={"token": token, "new_password": password})


def _create(
    env, h, slug="milo", services=("catalogue", "whatsapp_ai", "orders"), owner="owner@milo.example.com"
):
    r = env.client.post(
        f"{P}/tenants",
        headers=h,
        json={
            "name": "Milo Clothing",
            "slug": slug,
            "services": list(services),
            "owner_email": owner,
            "owner_name": "Mary Owner",
        },
    )
    return r


# ---- availability and identity separation -------------------------------------------------------
def test_console_is_disabled_until_configured(env):
    app.dependency_overrides.pop(get_platform_db)
    r = env.client.post(f"{P}/auth/login", json={"email": ADMIN, "password": PASSWORD})
    assert r.status_code == 503 and r.json()["code"] == "platform_disabled"


def test_no_route_creates_a_platform_admin_over_the_web(env):
    paths = set(app.openapi()["paths"])
    assert not [p for p in paths if p.startswith(P) and "admin" in p.replace("/auth", "")]
    for method in ("post", "put"):
        r = getattr(env.client, method)(f"{P}/admins", json={"email": "x@example.com"})
        assert r.status_code in (404, 405)


def test_requests_without_a_token_are_rejected(env):
    for method, path in [("get", "/tenants"), ("get", "/audit"), ("get", "/services"), ("get", "/auth/me")]:
        r = getattr(env.client, method)(P + path)
        assert r.status_code == 401, path


def test_tenant_tokens_do_not_work_on_the_console_and_vice_versa(env, admin):
    h_admin, _ = admin
    env.tenant("shop-a")
    env.user("shop-a", "owner@a.example.com")
    h_tenant = env.headers("owner@a.example.com")
    assert env.client.get(f"{P}/tenants", headers=h_tenant).status_code == 401
    assert env.client.get(f"{P}/auth/me", headers=h_tenant).status_code == 401
    assert env.client.get(f"{T}/auth/me", headers=h_admin).status_code == 401
    assert env.client.get(f"{T}/products", headers=h_admin).status_code == 401


# ---- sign-in, forced setup, two-step verification -----------------------------------------------
def test_new_admin_must_change_password_and_enrol_mfa_before_anything(env):
    env.platform_admin(ADMIN, mfa=False, must_change=True)
    body = env.platform_login(ADMIN)
    assert body["scope"] == "setup" and body["admin"]["must_change_password"] is True
    setup = {"Authorization": f"Bearer {body['access_token']}"}

    # a setup token reaches nothing but setup
    for path in ("/tenants", "/services", "/audit"):
        r = env.client.get(P + path, headers=setup)
        assert r.status_code == 403 and r.json()["code"] == "setup_required", path
    assert env.client.get(f"{P}/auth/me", headers=setup).json()["scope"] == "setup"

    # weak and wrong passwords are refused
    r = env.client.post(
        f"{P}/auth/change-password",
        headers=setup,
        json={"current_password": "nope", "new_password": NEW_PASSWORD},
    )
    assert r.status_code == 400 and r.json()["code"] == "wrong_password"
    r = env.client.post(
        f"{P}/auth/change-password",
        headers=setup,
        json={"current_password": PASSWORD, "new_password": "short"},
    )
    assert r.status_code == 422 and r.json()["code"] == "weak_password"

    r = env.client.post(
        f"{P}/auth/change-password",
        headers=setup,
        json={"current_password": PASSWORD, "new_password": NEW_PASSWORD},
    )
    assert r.status_code == 200
    after_change = r.json()
    assert after_change["scope"] == "setup"  # password done, but two-step verification is still missing
    setup = {"Authorization": f"Bearer {after_change['access_token']}"}
    assert env.client.get(f"{P}/tenants", headers=setup).status_code == 403

    # enrol two-step verification
    r = env.client.post(f"{P}/auth/mfa/setup", headers=setup)
    assert r.status_code == 200
    secret = r.json()["secret"]
    assert r.json()["otpauth_uri"].startswith("otpauth://totp/")
    wrong = env.client.post(f"{P}/auth/mfa/enable", headers=setup, json={"code": "000000"})
    assert wrong.status_code == 400 and wrong.json()["code"] == "invalid_code"
    r = env.client.post(f"{P}/auth/mfa/enable", headers=setup, json={"code": pyotp.TOTP(secret).now()})
    assert r.status_code == 200 and r.json() == {"mfa_enabled": True, "reauth_required": True}
    assert (
        env.client.get(f"{P}/tenants", headers=setup).status_code == 403
    )  # still not full: must sign in again
    assert env.client.post(f"{P}/auth/mfa/setup", headers=setup).status_code == 409

    # now a full sign-in works, and only with the second factor
    r = env.client.post(f"{P}/auth/login", json={"email": ADMIN, "password": NEW_PASSWORD})
    assert r.json().get("mfa_required") is True and "access_token" not in r.json()
    full = env.platform_headers(ADMIN, secret, NEW_PASSWORD)
    assert env.client.get(f"{P}/tenants", headers=full).status_code == 200


def test_mfa_code_replay_and_wrong_codes_are_rejected(env):
    secret = env.platform_admin(ADMIN)
    r = env.client.post(f"{P}/auth/login", json={"email": ADMIN, "password": PASSWORD})
    token = r.json()["mfa_token"]
    bad = env.client.post(f"{P}/auth/mfa/verify", json={"mfa_token": token, "code": "123456"})
    assert bad.status_code == 401 and bad.json()["code"] == "invalid_code"
    code = pyotp.TOTP(secret).now()
    assert env.client.post(f"{P}/auth/mfa/verify", json={"mfa_token": token, "code": code}).status_code == 200
    replay = env.client.post(f"{P}/auth/mfa/verify", json={"mfa_token": token, "code": code})
    assert replay.status_code == 401  # the same code cannot be used twice
    junk = env.client.post(f"{P}/auth/mfa/verify", json={"mfa_token": "x" * 30, "code": code})
    assert junk.status_code == 401


def test_wrong_password_is_generic_and_the_account_locks(env):
    env.platform_admin(ADMIN)
    unknown = env.client.post(
        f"{P}/auth/login", json={"email": "nobody@example.com", "password": WRONG_PASSWORD}
    )
    wrong = env.client.post(f"{P}/auth/login", json={"email": ADMIN, "password": WRONG_PASSWORD})
    assert unknown.status_code == wrong.status_code == 401
    assert unknown.json()["detail"] == wrong.json()["detail"]
    for _ in range(settings.login_max_failures):
        env.client.post(f"{P}/auth/login", json={"email": ADMIN, "password": WRONG_PASSWORD})
    locked = env.client.post(f"{P}/auth/login", json={"email": ADMIN, "password": PASSWORD})
    assert locked.status_code == 401  # correct password, but locked out


def test_disabled_admin_cannot_sign_in_or_use_an_existing_token(env, admin):
    h, _ = admin
    assert env.client.get(f"{P}/tenants", headers=h).status_code == 200
    with env.admin() as db:
        db.query(PlatformAdmin).update({"status": "disabled"})
        db.commit()
    assert env.client.get(f"{P}/tenants", headers=h).status_code == 401
    r = env.client.post(f"{P}/auth/login", json={"email": ADMIN, "password": PASSWORD})
    assert r.status_code == 403 and r.json()["code"] == "account_inactive"


def test_clearing_an_admins_mfa_cuts_off_their_full_token_immediately(env, admin):
    h, _ = admin
    with env.admin() as db:
        db.query(PlatformAdmin).update({"mfa_enabled": False})
        db.commit()
    assert env.client.get(f"{P}/tenants", headers=h).status_code == 401


def test_responses_are_never_cached(env, admin):
    h, _ = admin
    assert env.client.get(f"{P}/tenants", headers=h).headers["cache-control"] == "no-store"


# ---- creating businesses and owners -------------------------------------------------------------
def test_create_business_and_owner_end_to_end(env, admin):
    h, _ = admin
    r = _create(env, h)
    assert r.status_code == 201, r.text
    body = r.json()
    assert body["tenant"]["slug"] == "milo" and body["tenant"]["status"] == "active"
    assert body["tenant"]["services"] == ["catalogue", "orders", "whatsapp_ai"]
    assert body["tenant"]["owner_count"] == 1
    assert "temporary_password" not in r.text  # no password exists to send: the owner uses a one-time link
    assert accept_invite(env, body["invite"]).status_code == 204

    # the owner signs in with the password they chose and sees exactly the granted services
    login = env.client.post(f"{T}/auth/login", json={"email": "owner@milo.example.com", "password": PASSWORD})
    assert login.status_code == 200
    assert login.json()["must_change_password"] is False and login.json()["role"] == "owner"
    assert {s["key"] for s in login.json()["services"]} == {"catalogue", "whatsapp_ai", "orders"}

    # attributed to the administrator, with no password in the audit trail
    rows = env.rows(AuditLog, action="platform.create_tenant")
    assert len(rows) == 1 and rows[0].actor_user_id and rows[0].after["slug"] == "milo"
    with env.admin() as db:
        token = body["invite"]["url"].rsplit("/", 1)[1]
        for row in db.query(AuditLog).all():
            assert PASSWORD not in str(row.after) and token not in str(row.after)


def test_create_business_validation(env, admin):
    h, _ = admin
    assert _create(env, h).status_code == 201
    dup = _create(env, h, owner="other@milo.example.com")
    assert dup.status_code == 409 and dup.json()["code"] == "slug_taken"
    taken = _create(env, h, slug="milo-two")
    assert taken.status_code == 409 and taken.json()["code"] == "email_taken"
    assert _create(env, h, slug="Bad Slug!", owner="a@x.example.com").status_code == 422
    unknown = _create(env, h, slug="shop-x", services=("teleportation",), owner="b@x.example.com")
    assert unknown.status_code == 422 and unknown.json()["code"] == "unknown_service"
    bad_email = _create(env, h, slug="shop-y", owner="not-an-email")
    assert bad_email.status_code == 422
    # the failed attempts left nothing behind
    with env.admin() as db:
        assert {t.slug for t in db.query(Tenant)} == {"milo"}
        assert db.query(User).count() == 1


def test_list_search_and_detail(env, admin):
    h, _ = admin
    _create(env, h, slug="milo", owner="o1@milo.example.com")
    tid = _create(env, h, slug="zawadi", owner="o2@zawadi.example.com").json()["tenant"]["id"]
    items = env.client.get(f"{P}/tenants", headers=h).json()["items"]
    assert {i["slug"] for i in items} == {"milo", "zawadi"}
    assert [i["slug"] for i in env.client.get(f"{P}/tenants?q=zawa", headers=h).json()["items"]] == ["zawadi"]
    assert env.client.get(f"{P}/tenants?q=%25", headers=h).json()["items"] == []  # wildcards are literal
    detail = env.client.get(f"{P}/tenants/{tid}", headers=h).json()
    assert detail["name"] == "Milo Clothing" and detail["users"][0]["role"] == "owner"
    assert "password_hash" not in str(detail)
    assert env.client.get(f"{P}/tenants/does-not-exist", headers=h).status_code == 404


# ---- services -----------------------------------------------------------------------------------
def test_changing_services_takes_effect_immediately_for_the_business(env, admin):
    h, _ = admin
    body = _create(env, h).json()
    tid = body["tenant"]["id"]
    # owner settles their password and is working
    assert accept_invite(env, body["invite"], NEW_PASSWORD).status_code == 204
    first = env.client.post(
        f"{T}/auth/login", json={"email": "owner@milo.example.com", "password": NEW_PASSWORD}
    ).json()
    th = {"Authorization": f"Bearer {first['access_token']}"}
    assert env.client.get(f"{T}/products", headers=th).status_code == 200

    r = env.client.put(f"{P}/tenants/{tid}/services", headers=h, json={"services": ["orders"]})
    assert r.status_code == 200 and r.json()["services"] == ["orders"]
    denied = env.client.get(f"{T}/products", headers=th)
    assert denied.status_code == 403 and denied.json()["code"] == "service_not_enabled"
    me = env.client.get(f"{T}/auth/me", headers=th).json()
    assert [s["key"] for s in me["services"]] == ["orders"]

    r = env.client.put(f"{P}/tenants/{tid}/services", headers=h, json={"services": ["orders", "catalogue"]})
    assert r.json()["services"] == ["catalogue", "orders"]
    assert env.client.get(f"{T}/products", headers=th).status_code == 200

    audit = [a for a in env.rows(AuditLog, action="platform.set_services")]
    assert audit[-1].before["services"] == ["orders"] or audit[0].before["services"] == [
        "catalogue",
        "orders",
        "whatsapp_ai",
    ]
    bad = env.client.put(f"{P}/tenants/{tid}/services", headers=h, json={"services": ["nope"]})
    assert bad.status_code == 422 and bad.json()["code"] == "unknown_service"
    with env.admin() as db:  # the bad request changed nothing
        keys = {s.service_key for s in db.query(TenantService).filter_by(tenant_id=tid)}
    assert keys == {"catalogue", "orders"}


def test_tenant_owner_still_cannot_change_their_own_services_or_status(env, admin):
    h, _ = admin
    tid = _create(env, h).json()["tenant"]["id"]
    env.user("milo", "second@milo.example.com")
    th = env.headers("second@milo.example.com")
    for method, path, body in [
        ("put", f"{P}/tenants/{tid}/services", {"services": ["catalogue"]}),
        ("post", f"{P}/tenants/{tid}/status", {"status": "suspended"}),
        ("get", f"{P}/tenants", None),
    ]:
        r = env.client.request(method.upper(), path, headers=th, json=body)
        assert r.status_code == 401, path


def test_service_list_marks_planned_services(env, admin):
    h, _ = admin
    items = {s["key"]: s["available"] for s in env.client.get(f"{P}/services", headers=h).json()}
    assert items["catalogue"] is True and items["sales_payments"] is False


# ---- status, owners, user recovery --------------------------------------------------------------
def test_suspending_signs_everyone_out_and_reactivating_restores_access(env, admin):
    h, _ = admin
    tid = _create(env, h).json()["tenant"]["id"]
    env.user("milo", "staff@milo.example.com", role="staff")
    th = env.headers("staff@milo.example.com")
    login = env.login("staff@milo.example.com")
    assert env.client.get(f"{T}/products", headers=th).status_code == 200

    r = env.client.post(f"{P}/tenants/{tid}/status", headers=h, json={"status": "suspended"})
    assert r.status_code == 200 and r.json()["status"] == "suspended"
    assert env.client.get(f"{T}/products", headers=th).status_code == 403
    refresh = env.client.post(f"{T}/auth/refresh", json={"refresh_token": login["refresh_token"]})
    assert refresh.status_code == 401
    relogin = env.client.post(
        f"{T}/auth/login", json={"email": "staff@milo.example.com", "password": PASSWORD}
    )
    assert relogin.status_code == 403

    assert (
        env.client.post(f"{P}/tenants/{tid}/status", headers=h, json={"status": "active"}).status_code == 200
    )
    assert (
        env.client.post(
            f"{T}/auth/login", json={"email": "staff@milo.example.com", "password": PASSWORD}
        ).status_code
        == 200
    )
    bad = env.client.post(f"{P}/tenants/{tid}/status", headers=h, json={"status": "deleted"})
    assert bad.status_code == 422


def test_add_another_owner(env, admin):
    h, _ = admin
    tid = _create(env, h).json()["tenant"]["id"]
    r = env.client.post(
        f"{P}/tenants/{tid}/owners", headers=h, json={"email": "partner@milo.example.com", "name": "Partner"}
    )
    assert r.status_code == 201 and r.json()["user"]["role"] == "owner"
    assert "temporary_password" not in r.text
    assert accept_invite(env, r.json()["invite"]).status_code == 204
    login = env.client.post(
        f"{T}/auth/login", json={"email": "partner@milo.example.com", "password": PASSWORD}
    )
    assert login.status_code == 200 and login.json()["role"] == "owner"
    dup = env.client.post(
        f"{P}/tenants/{tid}/owners", headers=h, json={"email": "partner@milo.example.com", "name": "Again"}
    )
    assert dup.status_code == 409


def test_reset_password_reset_mfa_and_disable_user(env, admin):
    h, _ = admin
    tid = _create(env, h).json()["tenant"]["id"]
    uid = env.user("milo", "staff@milo.example.com", role="staff")
    with env.admin() as db:
        secret = __import__("app.security", fromlist=["x"]).new_totp_secret()
        from app import security

        db.query(User).filter_by(id=uid).update(
            {"mfa_enabled": True, "mfa_secret_enc": security.encrypt_secret(secret)}
        )
        db.commit()
    old = env.client.post(f"{T}/auth/login", json={"email": "staff@milo.example.com", "password": PASSWORD})
    assert old.json().get("mfa_required") is True

    r = env.client.post(f"{P}/tenants/{tid}/users/{uid}/reset-mfa", headers=h)
    assert r.status_code == 200 and r.json() == {"mfa_enabled": False}
    r = env.client.post(f"{P}/tenants/{tid}/users/{uid}/reset-password", headers=h)
    temp = r.json()["temporary_password"]
    assert (
        env.client.post(
            f"{T}/auth/login", json={"email": "staff@milo.example.com", "password": PASSWORD}
        ).status_code
        == 401
    )
    login = env.client.post(f"{T}/auth/login", json={"email": "staff@milo.example.com", "password": temp})
    assert login.status_code == 200 and login.json()["must_change_password"] is True

    r = env.client.post(f"{P}/tenants/{tid}/users/{uid}/status", headers=h, json={"status": "disabled"})
    assert r.status_code == 200 and r.json()["status"] == "disabled"
    assert (
        env.client.post(
            f"{T}/auth/login", json={"email": "staff@milo.example.com", "password": temp}
        ).status_code
        == 403
    )
    assert (
        env.client.post(
            f"{P}/tenants/{tid}/users/{uid}/status", headers=h, json={"status": "active"}
        ).status_code
        == 200
    )

    # a user of another business is not reachable through this business
    other = _create(env, h, slug="zawadi", owner="o@zawadi.example.com").json()["owner"]["id"]
    assert env.client.post(f"{P}/tenants/{tid}/users/{other}/reset-password", headers=h).status_code == 404
    assert env.client.post(f"{P}/tenants/{tid}/users/nope/reset-mfa", headers=h).status_code == 404


# ---- audit --------------------------------------------------------------------------------------
def test_platform_audit_lists_actions_with_the_actor_and_filters_by_business(env, admin):
    h, _ = admin
    a = _create(env, h, slug="milo", owner="o1@milo.example.com").json()["tenant"]["id"]
    _create(env, h, slug="zawadi", owner="o2@zawadi.example.com")
    env.client.put(f"{P}/tenants/{a}/services", headers=h, json={"services": ["orders"]})
    items = env.client.get(f"{P}/audit", headers=h).json()["items"]
    actions = [i["action"] for i in items]
    assert {
        "platform.create_tenant",
        "platform.create_owner",
        "platform.set_services",
        "platform.login",
    } <= set(actions)
    assert all(i["action"].startswith("platform.") for i in items)
    assert {i["actor"] for i in items} == {ADMIN}
    only = env.client.get(f"{P}/audit?tenant_id={a}", headers=h).json()["items"]
    assert only and {i["tenant_name"] for i in only} == {"Milo Clothing"}
    assert env.client.get(f"{P}/audit?limit=0", headers=h).status_code == 422


# ---- CLI bootstrap and recovery -----------------------------------------------------------------
def test_cli_creates_and_recovers_platform_admins(env):
    with env.admin() as db:
        temp = cli.create_platform_admin(db, "Boss@Jasiri.Example.com", "Boss")
        db.commit()
        with pytest.raises(SystemExit):
            cli.create_platform_admin(db, "boss@jasiri.example.com", "Boss again")
        with pytest.raises(SystemExit):
            cli.create_platform_admin(db, "not-an-email", "X")
    body = env.platform_login("boss@jasiri.example.com", temp)
    assert body["scope"] == "setup" and body["admin"]["must_change_password"] is True

    with env.admin() as db:
        db.query(PlatformAdmin).update({"mfa_enabled": True, "mfa_secret_enc": "x", "failed_login_count": 3})
        db.commit()
        new_temp = cli.reset_platform_admin(db, "boss@jasiri.example.com")
        db.commit()
        with pytest.raises(SystemExit):
            cli.reset_platform_admin(db, "ghost@jasiri.example.com")
    again = env.platform_login("boss@jasiri.example.com", new_temp)
    assert again["scope"] == "setup" and again["admin"]["mfa_enabled"] is False


def test_cli_and_console_share_the_same_rules(env, admin):
    h, _ = admin
    _create(env, h)
    with env.admin() as db:
        with pytest.raises(SystemExit):
            cli.create_tenant(db, "Dup", "milo", [])
        with pytest.raises(SystemExit):
            cli.create_tenant(db, "Bad", "x", [])


# ---- database-level separation (PostgreSQL only) ------------------------------------------------
@pytest.fixture()
def pg(env):
    if not env.postgres:
        pytest.skip("PostgreSQL only")
    return env


def _denied(engine, statement, params=None) -> bool:
    from sqlalchemy.exc import DBAPIError

    try:
        with engine.begin() as conn:
            conn.execute(text(statement), params or {})
    except DBAPIError as exc:
        return "permission denied" in str(exc.orig) or "row-level security" in str(exc.orig)
    return False


@pytest.mark.parametrize(
    "statement",
    [
        "select * from platform_admins",
        "insert into tenants (id, name, slug, status, currency, timezone, default_language, "
        "reservation_window_hours, created_at, updated_at) values ('x','x','xxx','active','KES','UTC','en',24,now(),now())",
        "delete from tenant_services",
        "insert into tenant_services (id, tenant_id, service_key, enabled_at) values ('x','x','catalogue',now())",
        "update tenants set status = 'suspended'",
    ],
)
def test_the_tenant_facing_role_cannot_touch_platform_data(pg, statement):
    assert _denied(pg.app_engine, statement)


@pytest.mark.parametrize(
    "statement",
    [
        "select * from products",
        "select * from customers",
        "select * from messages",
        "select * from payment_methods",
        "select * from webhook_events",
        "update audit_logs set action = 'tampered'",
        "delete from audit_logs",
        "delete from tenants",
        "delete from users",
        "delete from platform_admins",
        "insert into platform_admins (id, email, name, password_hash, status, must_change_password, "
        "failed_login_count, mfa_enabled, created_at) values ('x','a@b.co','n','h','active',true,0,false,now())",
        "update tenants set slug = 'hijack'",
        "update users set email = 'hijack@example.com'",
    ],
)
def test_the_platform_role_is_confined_to_platform_work(pg, statement):
    assert _denied(pg.platform_engine, statement)


def test_the_platform_role_cannot_bypass_row_level_security(pg):
    with pg.platform_engine.connect() as conn:
        row = conn.execute(
            text(
                "select rolsuper, rolbypassrls, rolcreatedb, rolcreaterole from pg_roles where rolname = current_user"
            )
        ).one()
    assert tuple(row) == (False, False, False, False)


def test_platform_role_works_across_tenants_for_what_it_needs(pg, admin):
    h, _ = admin
    _create(pg, h, slug="milo", owner="o1@milo.example.com")
    _create(pg, h, slug="zawadi", owner="o2@zawadi.example.com")
    with pg.platform_engine.connect() as conn:
        assert conn.execute(text("select count(*) from tenant_services")).scalar() == 6
        assert (
            conn.execute(text("select count(*) from audit_logs where action like 'platform.%'")).scalar() >= 4
        )
