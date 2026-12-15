"""Tenant A must never read or change tenant B's data, by guessing ids, filtering or crafting requests."""

import pytest

from app.models import AuditLog

API = "/api/v1"


@pytest.fixture()
def two(env):
    ids = {}
    for t in ("a", "b"):
        env.tenant(f"shop-{t}")
        env.user(f"shop-{t}", f"owner@{t}.example.com")
    ha, hb = env.headers("owner@a.example.com"), env.headers("owner@b.example.com")
    for h, tag in ((ha, "A"), (hb, "B")):
        p = env.client.post(f"{API}/products", headers=h, json={"name": f"{tag} product"}).json()
        v = env.client.post(
            f"{API}/products/{p['id']}/variants",
            headers=h,
            json={"price": "100", "initial_stock": 2, "sku": f"SKU-{tag}"},
        ).json()
        pm = env.client.post(
            f"{API}/business/payment-methods",
            headers=h,
            json={"type": "cash_on_delivery", "label": f"COD {tag}"},
        ).json()
        faq = env.client.post(
            f"{API}/business/faqs", headers=h, json={"language": "en", "question": f"Q {tag}", "answer": "A"}
        ).json()
        zone = env.client.post(
            f"{API}/business/delivery-zones", headers=h, json={"name": f"Zone {tag}", "fee": "100"}
        ).json()
        ids[tag] = {"p": p["id"], "v": v["id"], "pm": pm["id"], "faq": faq["id"], "zone": zone["id"]}
    return env, ha, hb, ids


def test_lists_only_show_own_data(two):
    env, ha, hb, ids = two
    assert [p["name"] for p in env.client.get(f"{API}/products", headers=ha).json()["items"]] == ["A product"]
    assert [x["label"] for x in env.client.get(f"{API}/business/payment-methods", headers=ha).json()] == [
        "COD A"
    ]
    assert [x["question"] for x in env.client.get(f"{API}/business/faqs", headers=ha).json()] == ["Q A"]
    assert [x["name"] for x in env.client.get(f"{API}/business/delivery-zones", headers=ha).json()] == [
        "Zone A"
    ]
    logs = env.client.get(f"{API}/business/audit-logs", headers=ha).json()["items"]
    assert logs and all("B" not in str(entry["after"]) for entry in logs)


def test_guessing_another_tenants_ids_returns_404_never_the_data(two):
    env, ha, hb, ids = two
    b = ids["B"]
    p, v = b["p"], b["v"]
    attempts = [
        ("GET", f"/products/{p}", None),
        ("PATCH", f"/products/{p}", {"name": "hacked"}),
        ("DELETE", f"/products/{p}", None),
        ("POST", f"/products/{p}/variants", {"price": "1"}),
        ("PATCH", f"/products/{p}/variants/{v}", {"price": "1"}),
        ("POST", f"/products/{p}/variants/{v}/stock-adjustments", {"delta": -1, "reason": "adjustment"}),
        ("GET", f"/products/{p}/variants/{v}/stock-movements", None),
        ("PATCH", f"/business/payment-methods/{b['pm']}", {"label": "hacked"}),
        ("PATCH", f"/business/faqs/{b['faq']}", {"answer": "hacked"}),
        ("DELETE", f"/business/faqs/{b['faq']}", None),
        ("PATCH", f"/business/delivery-zones/{b['zone']}", {"fee": "0"}),
    ]
    for method, path, body in attempts:
        r = env.client.request(method, API + path, headers=ha, json=body)
        assert r.status_code == 404, f"{method} {path} -> {r.status_code}"
    # tenant B's data is untouched
    assert env.client.get(f"{API}/products/{p}", headers=hb).json()["name"] == "B product"
    assert env.client.get(f"{API}/products/{p}", headers=hb).json()["variants"][0]["stock_qty"] == 2


def test_a_variant_cannot_be_reached_through_the_wrong_product(two):
    env, ha, _, ids = two
    other = env.client.post(f"{API}/products", headers=ha, json={"name": "Other"}).json()["id"]
    r = env.client.patch(f"{API}/products/{other}/variants/{ids['A']['v']}", headers=ha, json={"price": "1"})
    assert r.status_code == 404


def test_client_supplied_tenant_id_is_ignored_or_rejected(two):
    env, ha, hb, ids = two
    r = env.client.post(f"{API}/products", headers=ha, json={"name": "x", "tenant_id": "whatever"})
    assert r.status_code == 422
    r = env.client.post(f"{API}/products", headers={**ha, "X-Tenant-ID": "other"}, json={"name": "legit"})
    assert r.status_code == 201
    assert "legit" not in [p["name"] for p in env.client.get(f"{API}/products", headers=hb).json()["items"]]


def test_sku_uniqueness_does_not_leak_across_tenants(two):
    env, ha, _, ids = two
    p = ids["A"]["p"]
    # B already uses SKU-B; A may use the same string independently
    r = env.client.post(f"{API}/products/{p}/variants", headers=ha, json={"price": "1", "sku": "SKU-B"})
    assert r.status_code == 201


def test_audit_entries_are_written_to_the_acting_tenant(two):
    env, *_ = two
    tenants = {a.tenant_id for a in env.rows(AuditLog)}
    assert len(tenants) == 2 and None not in tenants
