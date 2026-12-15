import time
from datetime import UTC, datetime, timedelta

import pyotp

from app import security
from app.config import settings
from app.models import AuditLog, RefreshSession, User
from tests.conftest import PASSWORD


def _seed(env, role="owner", **kw):
    env.tenant("shop-a")
    env.user("shop-a", "owner@a.example.com", role=role, **kw)


def test_login_returns_tokens_profile_and_only_enabled_services(env):
    env.tenant("shop-a", services=("catalogue",))
    env.user("shop-a", "owner@a.example.com")

    body = env.login("owner@a.example.com")

    assert body["role"] == "owner" and body["tenant"]["slug"] == "shop-a"
    assert [s["key"] for s in body["services"]] == ["catalogue"]  # other services are not even listed
    assert body["access_token"] and body["refresh_token"]
    assert any(a.action == "auth.login" for a in env.rows(AuditLog))


def test_wrong_password_and_unknown_user_look_identical(env):
    _seed(env)
    wrong = env.client.post(
        "/api/v1/auth/login", json={"email": "owner@a.example.com", "password": "nope-nope-nope"}
    )
    unknown = env.client.post(
        "/api/v1/auth/login", json={"email": "ghost@a.example.com", "password": "nope-nope-nope"}
    )
    assert wrong.status_code == unknown.status_code == 401
    assert wrong.json()["detail"] == unknown.json()["detail"]
    assert wrong.headers["content-type"].startswith("application/problem+json")
    assert wrong.json()["request_id"]


def test_account_locks_after_repeated_failures_even_for_correct_password(env, monkeypatch):
    monkeypatch.setattr(settings, "login_max_failures", 3)
    _seed(env)
    for _ in range(3):
        assert (
            env.client.post(
                "/api/v1/auth/login", json={"email": "owner@a.example.com", "password": "x" * 14}
            ).status_code
            == 401
        )
    locked = env.client.post(
        "/api/v1/auth/login", json={"email": "owner@a.example.com", "password": PASSWORD}
    )
    assert locked.status_code == 401  # locked accounts give the same generic answer

    with env.admin() as db:  # lock expires
        u = db.query(User).filter_by(email="owner@a.example.com").one()
        u.locked_until = datetime.now(UTC) - timedelta(minutes=1)
        db.commit()
    assert (
        env.client.post(
            "/api/v1/auth/login", json={"email": "owner@a.example.com", "password": PASSWORD}
        ).status_code
        == 200
    )


def test_ip_rate_limit_on_login(env, monkeypatch):
    monkeypatch.setattr(settings, "login_ip_limit", 3)
    _seed(env)
    codes = [
        env.client.post(
            "/api/v1/auth/login", json={"email": "z@a.example.com", "password": "x" * 14}
        ).status_code
        for _ in range(4)
    ]
    assert codes == [401, 401, 401, 429]


def test_disabled_user_and_suspended_tenant_cannot_sign_in(env):
    env.tenant("shop-a")
    env.user("shop-a", "off@a.example.com", status="disabled")
    assert (
        env.client.post(
            "/api/v1/auth/login", json={"email": "off@a.example.com", "password": PASSWORD}
        ).status_code
        == 403  # correct password, switched-off account: say so clearly
    )
    wrong = env.client.post("/api/v1/auth/login", json={"email": "off@a.example.com", "password": "x" * 14})
    assert wrong.status_code == 401  # wrong password stays generic
    env.tenant("shop-b", status="suspended")
    env.user("shop-b", "owner@b.example.com")
    assert (
        env.client.post(
            "/api/v1/auth/login", json={"email": "owner@b.example.com", "password": PASSWORD}
        ).status_code
        == 403
    )


def test_endpoints_require_a_valid_token(env):
    _seed(env)
    assert env.client.get("/api/v1/business/profile").status_code == 401
    assert (
        env.client.get("/api/v1/business/profile", headers={"Authorization": "Bearer junk"}).status_code
        == 401
    )


def test_auth_returns_503_until_secret_key_configured(env, monkeypatch):
    _seed(env)
    monkeypatch.setattr(settings, "secret_key", "")
    r = env.client.post("/api/v1/auth/login", json={"email": "owner@a.example.com", "password": PASSWORD})
    assert r.status_code == 503 and r.json()["code"] == "auth_not_configured"


def test_refresh_rotates_and_reuse_revokes_the_family(env):
    _seed(env)
    first = env.login("owner@a.example.com")
    second = env.client.post("/api/v1/auth/refresh", json={"refresh_token": first["refresh_token"]})
    assert second.status_code == 200 and second.json()["refresh_token"] != first["refresh_token"]

    with env.admin() as db:  # make the first token "old" so replay is treated as theft, not a double-click
        s = db.query(RefreshSession).filter_by(token_hash=security.hash_token(first["refresh_token"])).one()
        s.used_at = datetime.now(UTC) - timedelta(minutes=5)
        db.commit()
    replay = env.client.post("/api/v1/auth/refresh", json={"refresh_token": first["refresh_token"]})
    assert replay.status_code == 401
    # the legitimately rotated token is now dead too
    again = env.client.post("/api/v1/auth/refresh", json={"refresh_token": second.json()["refresh_token"]})
    assert again.status_code == 401


def test_logout_revokes_the_session(env):
    _seed(env)
    tokens = env.login("owner@a.example.com")
    assert (
        env.client.post("/api/v1/auth/logout", json={"refresh_token": tokens["refresh_token"]}).status_code
        == 204
    )
    assert (
        env.client.post("/api/v1/auth/refresh", json={"refresh_token": tokens["refresh_token"]}).status_code
        == 401
    )


def test_temporary_password_must_be_changed_before_anything_else(env):
    _seed(env, must_change=True)
    tokens = env.login("owner@a.example.com")
    h = {"Authorization": f"Bearer {tokens['access_token']}"}
    assert tokens["must_change_password"] is True
    blocked = env.client.get("/api/v1/business/profile", headers=h)
    assert blocked.status_code == 403 and blocked.json()["code"] == "password_change_required"
    assert env.client.get("/api/v1/auth/me", headers=h).status_code == 200

    weak = env.client.post(
        "/api/v1/auth/change-password",
        headers=h,
        json={"current_password": PASSWORD, "new_password": "short"},
    )
    assert weak.status_code == 422
    wrong = env.client.post(
        "/api/v1/auth/change-password",
        headers=h,
        json={"current_password": "wrong-wrong-wrong", "new_password": "A-Brand-New-Passphrase-7"},
    )
    assert wrong.status_code == 400

    ok = env.client.post(
        "/api/v1/auth/change-password",
        headers=h,
        json={"current_password": PASSWORD, "new_password": "A-Brand-New-Passphrase-7"},
    )
    assert ok.status_code == 200 and ok.json()["must_change_password"] is False
    new_h = {"Authorization": f"Bearer {ok.json()['access_token']}"}
    assert env.client.get("/api/v1/business/profile", headers=new_h).status_code == 200
    # old refresh token no longer works, old password no longer logs in
    assert (
        env.client.post("/api/v1/auth/refresh", json={"refresh_token": tokens["refresh_token"]}).status_code
        == 401
    )
    assert (
        env.client.post(
            "/api/v1/auth/login", json={"email": "owner@a.example.com", "password": PASSWORD}
        ).status_code
        == 401
    )


def test_password_policy():
    assert security.password_problem("short") is not None
    assert security.password_problem("owner-owner-owner", "owner@a.example.com") is not None
    assert security.password_problem("aaaaaaaaaaaaaaaa") is not None
    assert security.password_problem("Correct-Horse-Battery-9", "x@a.example.com") is None


def test_mfa_enrol_login_challenge_replay_and_disable(env):
    _seed(env)
    h = env.headers("owner@a.example.com")
    setup = env.client.post("/api/v1/auth/mfa/setup", headers=h).json()
    totp = pyotp.TOTP(setup["secret"])
    assert env.client.post("/api/v1/auth/mfa/enable", headers=h, json={"code": "000000"}).status_code == 400
    assert env.client.post("/api/v1/auth/mfa/enable", headers=h, json={"code": totp.now()}).status_code == 200

    with env.admin() as db:  # the secret is encrypted at rest, never stored in the clear
        stored = db.query(User).filter_by(email="owner@a.example.com").one().mfa_secret_enc
        assert setup["secret"] not in stored

    challenge = env.client.post(
        "/api/v1/auth/login", json={"email": "owner@a.example.com", "password": PASSWORD}
    ).json()
    assert challenge["mfa_required"] is True and "access_token" not in challenge

    # a code from the same 30s step already used at enrolment is rejected (replay protection)
    bad = env.client.post(
        "/api/v1/auth/mfa/verify", json={"mfa_token": challenge["mfa_token"], "code": totp.now()}
    )
    assert bad.status_code == 401
    next_code = totp.at(int(time.time()) + 30)  # next step is within the accepted drift window
    good = env.client.post(
        "/api/v1/auth/mfa/verify", json={"mfa_token": challenge["mfa_token"], "code": next_code}
    )
    assert good.status_code == 200 and good.json()["access_token"]

    # a normal access token is not accepted as an MFA token
    assert (
        env.client.post(
            "/api/v1/auth/mfa/verify",
            json={"mfa_token": good.json()["access_token"], "code": totp.at(int(time.time()) + 60)},
        ).status_code
        == 401
    )

    h2 = {"Authorization": f"Bearer {good.json()['access_token']}"}
    with env.admin() as db:  # simulate 30+ seconds passing so a fresh code is acceptable
        db.query(User).filter_by(email="owner@a.example.com").one().mfa_last_step = 0
        db.commit()
    off = env.client.post(
        "/api/v1/auth/mfa/disable", headers=h2, json={"password": PASSWORD, "code": totp.now()}
    )
    assert off.status_code == 200
    again = env.client.post("/api/v1/auth/login", json={"email": "owner@a.example.com", "password": PASSWORD})
    assert again.json().get("access_token")


def test_existing_sessions_die_when_the_user_or_business_is_switched_off(env):
    from app.models import Membership, Tenant

    env.tenant("shop-a")
    env.user("shop-a", "owner@a.example.com")
    env.user("shop-a", "staff@a.example.com", role="staff")
    staff = env.login("staff@a.example.com")
    headers = {"Authorization": f"Bearer {staff['access_token']}"}
    assert env.client.get("/api/v1/business/profile", headers=headers).status_code == 200

    with env.admin() as db:  # membership disabled: the very next request is refused, token not yet expired
        db.query(Membership).filter_by(role="staff").one().status = "disabled"
        db.commit()
    assert env.client.get("/api/v1/business/profile", headers=headers).status_code == 403
    assert (
        env.client.post("/api/v1/auth/refresh", json={"refresh_token": staff["refresh_token"]}).status_code
        == 401
    )

    owner = env.login("owner@a.example.com")
    oh = {"Authorization": f"Bearer {owner['access_token']}"}
    assert env.client.get("/api/v1/business/profile", headers=oh).status_code == 200
    with env.admin() as db:  # tenant suspended: everyone in it is locked out immediately
        db.query(Tenant).filter_by(slug="shop-a").one().status = "suspended"
        db.commit()
    assert env.client.get("/api/v1/business/profile", headers=oh).status_code == 403
    assert (
        env.client.post("/api/v1/auth/refresh", json={"refresh_token": owner["refresh_token"]}).status_code
        == 401
    )


def test_a_token_for_one_business_is_useless_against_another(env):
    import jwt

    env.tenant("shop-a")
    env.tenant("shop-b")
    env.user("shop-a", "owner@a.example.com")
    env.user("shop-b", "owner@b.example.com")
    b_id = env.login("owner@b.example.com")["tenant"]["id"]
    a_tokens = env.login("owner@a.example.com")
    claims = jwt.decode(a_tokens["access_token"], options={"verify_signature": False})
    forged = jwt.encode({**claims, "tid": b_id}, "wrong-key-wrong-key-wrong-key-wrong-key", algorithm="HS256")
    assert (
        env.client.get("/api/v1/business/profile", headers={"Authorization": f"Bearer {forged}"}).status_code
        == 401
    )
    # even a correctly signed token cannot move a user into a tenant they do not belong to
    real = jwt.encode({**claims, "tid": b_id}, "test-secret-key-that-is-at-least-32-chars", algorithm="HS256")
    assert (
        env.client.get("/api/v1/business/profile", headers={"Authorization": f"Bearer {real}"}).status_code
        == 401
    )


def test_unsigned_and_wrong_type_tokens_are_refused(env):
    import jwt

    env.tenant("shop-a")
    uid = env.user("shop-a", "owner@a.example.com")
    none_alg = jwt.encode({"sub": uid, "typ": "access", "exp": 9999999999}, key="", algorithm="none")
    assert (
        env.client.get(
            "/api/v1/business/profile", headers={"Authorization": f"Bearer {none_alg}"}
        ).status_code
        == 401
    )
    refresh_as_access = env.login("owner@a.example.com")["refresh_token"]
    assert (
        env.client.get(
            "/api/v1/business/profile", headers={"Authorization": f"Bearer {refresh_as_access}"}
        ).status_code
        == 401
    )
