import pytest

from app import cli
from app.models import AuditLog, Membership, RefreshSession, User
from tests.conftest import PASSWORD

API = "/api/v1"


@pytest.fixture()
def shop(env):
    env.tenant("shop-a")
    env.user("shop-a", "owner@a.example.com", role="owner")
    env.user("shop-a", "staff@a.example.com", role="staff")
    env.user("shop-a", "viewer@a.example.com", role="read_only")
    return {r: env.headers(f"{r}@a.example.com") for r in ("owner", "staff")} | {
        "read_only": env.headers("viewer@a.example.com")
    }


# ---- role-based user creation ------------------------------------------------------------------
def test_owner_creates_staff_and_read_only_with_one_time_temporary_password(env, shop):
    r = env.client.post(
        f"{API}/business/users",
        headers=shop["owner"],
        json={"email": "New@A.example.com", "name": "New Staff", "role": "staff"},
    )
    assert r.status_code == 201
    body = r.json()
    assert body["role"] == "staff" and body["must_change_password"] is True and body["temporary_password"]
    assert "temporary_password" not in env.client.get(f"{API}/business/users", headers=shop["owner"]).text

    login = env.client.post(
        f"{API}/auth/login", json={"email": "new@a.example.com", "password": body["temporary_password"]}
    )
    assert login.status_code == 200 and login.json()["must_change_password"] is True
    assert any(a.action == "user.create" for a in env.rows(AuditLog))


def test_nobody_can_create_an_owner_through_the_api(env, shop):
    r = env.client.post(
        f"{API}/business/users",
        headers=shop["owner"],
        json={"email": "boss@a.example.com", "name": "Boss", "role": "owner"},
    )
    assert r.status_code == 422


@pytest.mark.parametrize("who", ["staff", "read_only"])
def test_staff_and_read_only_cannot_manage_users(env, shop, who):
    h = shop[who]
    assert env.client.get(f"{API}/business/users", headers=h).status_code == 403
    assert (
        env.client.post(
            f"{API}/business/users",
            headers=h,
            json={"email": "x@a.example.com", "name": "X", "role": "staff"},
        ).status_code
        == 403
    )
    with env.admin() as db:
        target = db.query(User).filter_by(email="viewer@a.example.com").one().id
    assert env.client.post(f"{API}/business/users/{target}/reset-password", headers=h).status_code == 403


def test_duplicate_email_is_refused_without_revealing_where(env, shop):
    r = env.client.post(
        f"{API}/business/users",
        headers=shop["owner"],
        json={"email": "staff@a.example.com", "name": "Dup", "role": "staff"},
    )
    assert r.status_code == 409 and r.json()["code"] == "email_unavailable"


def test_owner_cannot_manage_owners_or_self(env, shop):
    with env.admin() as db:
        owner_id = db.query(User).filter_by(email="owner@a.example.com").one().id
    for call in (
        lambda: env.client.patch(
            f"{API}/business/users/{owner_id}", headers=shop["owner"], json={"status": "disabled"}
        ),
        lambda: env.client.post(f"{API}/business/users/{owner_id}/reset-password", headers=shop["owner"]),
    ):
        assert call().status_code == 403


def test_owner_can_change_role_disable_and_reset_password_revoking_sessions(env, shop):
    with env.admin() as db:
        staff_id = db.query(User).filter_by(email="staff@a.example.com").one().id
    staff_tokens = env.login("staff@a.example.com")

    r = env.client.patch(
        f"{API}/business/users/{staff_id}", headers=shop["owner"], json={"role": "read_only"}
    )
    assert r.status_code == 200 and r.json()["role"] == "read_only"

    reset = env.client.post(f"{API}/business/users/{staff_id}/reset-password", headers=shop["owner"])
    temp = reset.json()["temporary_password"]
    assert (
        env.client.post(
            f"{API}/auth/refresh", json={"refresh_token": staff_tokens["refresh_token"]}
        ).status_code
        == 401
    )
    assert (
        env.client.post(
            f"{API}/auth/login", json={"email": "staff@a.example.com", "password": PASSWORD}
        ).status_code
        == 401
    )
    assert (
        env.client.post(
            f"{API}/auth/login", json={"email": "staff@a.example.com", "password": temp}
        ).status_code
        == 200
    )

    off = env.client.patch(
        f"{API}/business/users/{staff_id}", headers=shop["owner"], json={"status": "disabled"}
    )
    assert off.status_code == 200
    assert (
        env.client.post(
            f"{API}/auth/login", json={"email": "staff@a.example.com", "password": temp}
        ).status_code
        == 403  # membership switched off: cannot sign in
    )
    assert all(s.revoked_at for s in env.rows(RefreshSession, user_id=staff_id))


def test_owner_cannot_touch_users_of_another_tenant(env, shop):
    env.tenant("shop-b")
    other = env.user("shop-b", "staff@b.example.com", role="staff")
    for call in (
        lambda: env.client.patch(
            f"{API}/business/users/{other}", headers=shop["owner"], json={"status": "disabled"}
        ),
        lambda: env.client.post(f"{API}/business/users/{other}/reset-password", headers=shop["owner"]),
    ):
        assert call().status_code == 404
    assert env.rows(Membership, user_id=other)[0].status == "active"


# ---- permission matrix -------------------------------------------------------------------------
@pytest.mark.parametrize(
    ("method", "path", "body", "owner", "staff", "read_only"),
    [
        ("GET", "/business/profile", None, 200, 200, 200),
        ("PATCH", "/business/profile", {"business_hours": "Mon-Sat 9-6"}, 200, 403, 403),
        ("GET", "/business/audit-logs", None, 200, 403, 403),
        ("GET", "/business/payment-methods", None, 200, 200, 200),
        ("POST", "/business/payment-methods", {"type": "cash_on_delivery", "label": "COD"}, 201, 403, 403),
        ("POST", "/business/delivery-zones", {"name": "CBD", "fee": "200"}, 201, 403, 403),
        ("POST", "/business/faqs", {"language": "en", "question": "Hours?", "answer": "9-6"}, 201, 201, 403),
        ("GET", "/business/faqs", None, 200, 200, 200),
        ("POST", "/products", {"name": "Jeans"}, 201, 201, 403),
        ("GET", "/products", None, 200, 200, 200),
    ],
)
def test_permission_matrix(env, shop, method, path, body, owner, staff, read_only):
    for role, expected in (("owner", owner), ("staff", staff), ("read_only", read_only)):
        r = env.client.request(method, API + path, headers=shop[role], json=body)
        assert r.status_code == expected, f"{role} {method} {path}: {r.status_code} {r.text[:200]}"


# ---- service entitlements ----------------------------------------------------------------------
SERVICE_ENDPOINTS = {
    "catalogue": ("GET", "/products"),
    "whatsapp_ai": ("GET", "/business/faqs"),
    "orders": ("GET", "/business/payment-methods"),
}


def test_tenant_only_reaches_the_services_it_was_granted(env):
    env.tenant("shop-a", services=("catalogue",))
    env.user("shop-a", "owner@a.example.com")
    h = env.headers("owner@a.example.com")

    assert env.client.get(f"{API}/products", headers=h).status_code == 200
    for key in ("whatsapp_ai", "orders"):
        method, path = SERVICE_ENDPOINTS[key]
        r = env.client.request(method, API + path, headers=h)
        assert r.status_code == 403 and r.json()["code"] == "service_not_enabled", key
    # core stays available
    assert env.client.get(f"{API}/business/profile", headers=h).status_code == 200
    me = env.client.get(f"{API}/auth/me", headers=h).json()
    assert [s["key"] for s in me["services"]] == ["catalogue"]


def test_entitlements_are_per_tenant_and_changeable_only_by_the_platform_admin(env):
    env.tenant("shop-a", services=("catalogue",))
    env.tenant("shop-b", services=("whatsapp_ai",))
    env.user("shop-a", "owner@a.example.com")
    env.user("shop-b", "owner@b.example.com")
    ha, hb = env.headers("owner@a.example.com"), env.headers("owner@b.example.com")
    assert env.client.get(f"{API}/products", headers=ha).status_code == 200
    assert env.client.get(f"{API}/products", headers=hb).status_code == 403
    assert env.client.get(f"{API}/business/faqs", headers=hb).status_code == 200

    # a tenant owner has no endpoint to grant themselves a service
    for path in ("/business/services", "/admin/tenants", "/business/entitlements"):
        assert env.client.post(API + path, headers=ha, json={"service": "orders"}).status_code in (404, 405)

    with env.admin() as db:  # platform admin (CLI logic) grants and revokes
        tenant = cli._tenant(db, "shop-a")
        cli._grant(db, tenant, ["orders"])
        db.commit()
    assert (
        env.client.get(f"{API}/business/payment-methods", headers=ha).status_code == 200
    )  # same token, next request
    with env.admin() as db:
        from app.models import TenantService

        db.query(TenantService).filter_by(service_key="orders").delete()
        db.commit()
    assert env.client.get(f"{API}/business/payment-methods", headers=ha).status_code == 403


def test_cli_rejects_unknown_services():
    with pytest.raises(SystemExit):
        cli._services("catalogue,teleportation")


def test_security_headers_and_no_caching_of_auth_responses(env):
    env.tenant("shop-a")
    env.user("shop-a", "owner@a.example.com")
    r = env.client.post(
        f"{API}/auth/login", json={"email": "owner@a.example.com", "password": "Correct-Horse-Battery-9"}
    )
    assert r.headers["cache-control"] == "no-store" and r.headers["x-content-type-options"] == "nosniff"
    assert r.headers["referrer-policy"] == "no-referrer"
    assert "cache-control" not in env.client.get("/health").headers or "no-store" not in env.client.get(
        "/health"
    ).headers.get("cache-control", "")


def test_cors_does_not_allow_credentialed_cross_site_requests(env):
    r = env.client.options(
        f"{API}/auth/login",
        headers={"Origin": "http://localhost:5173", "Access-Control-Request-Method": "POST"},
    )
    assert r.headers.get("access-control-allow-credentials") != "true"
