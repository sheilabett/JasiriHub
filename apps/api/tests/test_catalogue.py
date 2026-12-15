import threading

import pytest

from app.models import AuditLog, ProductVariant, StockMovement

API = "/api/v1"


@pytest.fixture()
def shop(env):
    env.tenant("shop-a")
    env.user("shop-a", "owner@a.example.com", role="owner")
    env.user("shop-a", "staff@a.example.com", role="staff")
    return env, env.headers("owner@a.example.com"), env.headers("staff@a.example.com")


def _product(env, h, name="Black jeans", **kw):
    r = env.client.post(f"{API}/products", headers=h, json={"name": name, "category": "Bottoms", **kw})
    assert r.status_code == 201, r.text
    return r.json()


def _variant(env, h, pid, **kw):
    body = {"size": "32", "colour": "Black", "price": "2500.00", "initial_stock": 5, **kw}
    r = env.client.post(f"{API}/products/{pid}/variants", headers=h, json=body)
    assert r.status_code == 201, r.text
    return r.json()


def test_product_and_variant_lifecycle_with_opening_stock_ledger(shop):
    env, h, _ = shop
    p = _product(env, h)
    v = _variant(env, h, p["id"], sku="JNS-BLK-32")
    assert v["stock_qty"] == 5 and v["available_qty"] == 5 and v["price"] == "2500.00"

    moves = env.client.get(f"{API}/products/{p['id']}/variants/{v['id']}/stock-movements", headers=h).json()
    assert [(m["delta"], m["quantity_after"], m["reason"]) for m in moves["items"]] == [(5, 5, "opening")]

    got = env.client.get(f"{API}/products/{p['id']}", headers=h).json()
    assert got["variants"][0]["sku"] == "JNS-BLK-32"


def test_stock_adjustments_are_ledgered_and_cannot_go_negative(shop):
    env, h, staff = shop
    p = _product(env, h)
    v = _variant(env, h, p["id"], initial_stock=3)
    base = f"{API}/products/{p['id']}/variants/{v['id']}/stock-adjustments"

    ok = env.client.post(base, headers=staff, json={"delta": -2, "reason": "damage", "note": "water damage"})
    assert ok.status_code == 201 and ok.json()["stock_qty"] == 1
    assert env.client.post(base, headers=h, json={"delta": 10, "reason": "restock"}).json()["stock_qty"] == 11

    too_much = env.client.post(base, headers=h, json={"delta": -50, "reason": "adjustment"})
    assert too_much.status_code == 409 and too_much.json()["code"] == "insufficient_stock"
    assert env.client.post(base, headers=h, json={"delta": 0, "reason": "adjustment"}).status_code == 422
    assert env.client.post(base, headers=h, json={"delta": 1, "reason": "sale_committed"}).status_code == 422

    ledger = env.rows(StockMovement, variant_id=v["id"])
    assert sum(m.delta for m in ledger) == env.rows(ProductVariant, id=v["id"])[0].stock_qty == 11
    assert all(m.actor_user_id for m in ledger)


def test_price_change_is_audited_with_before_and_after(shop):
    env, h, staff = shop
    p = _product(env, h)
    v = _variant(env, h, p["id"])
    r = env.client.patch(
        f"{API}/products/{p['id']}/variants/{v['id']}", headers=staff, json={"price": "2700"}
    )
    assert r.status_code == 200 and r.json()["price"] == "2700.00"
    log = [a for a in env.rows(AuditLog) if a.action == "variant.price_change"]
    assert len(log) == 1 and log[0].before["price"] == "2500.00" and log[0].after["price"] == "2700.00"


def test_stock_cannot_be_set_directly_through_variant_patch(shop):
    env, h, _ = shop
    p = _product(env, h)
    v = _variant(env, h, p["id"])
    r = env.client.patch(f"{API}/products/{p['id']}/variants/{v['id']}", headers=h, json={"stock_qty": 999})
    assert r.status_code == 422  # unknown field: stock only changes through the ledgered endpoint


def test_invalid_input_is_rejected(shop):
    env, h, _ = shop
    p = _product(env, h)
    for price in ("-1", "abc", "1.234", "99999999999999"):
        r = env.client.post(f"{API}/products/{p['id']}/variants", headers=h, json={"price": price})
        assert r.status_code == 422, price
    assert env.client.post(f"{API}/products", headers=h, json={"name": ""}).status_code == 422
    assert (
        env.client.post(f"{API}/products", headers=h, json={"name": "x", "tenant_id": "other"}).status_code
        == 422
    )


def test_sku_is_unique_per_tenant(shop):
    env, h, _ = shop
    p = _product(env, h)
    _variant(env, h, p["id"], sku="DUP-1")
    r = env.client.post(f"{API}/products/{p['id']}/variants", headers=h, json={"price": "10", "sku": "DUP-1"})
    assert r.status_code == 409 and r.json()["code"] == "sku_taken"


def test_products_are_deactivated_not_deleted_and_filterable(shop):
    env, h, _ = shop
    keep, drop = _product(env, h, "Keep"), _product(env, h, "Drop")
    assert env.client.delete(f"{API}/products/{drop['id']}", headers=h).status_code == 204
    active = env.client.get(f"{API}/products?active=true", headers=h).json()["items"]
    assert [p["name"] for p in active] == ["Keep"]
    assert env.client.get(f"{API}/products/{drop['id']}", headers=h).json()["active"] is False
    assert env.client.get(f"{API}/products?q=kee", headers=h).json()["items"][0]["id"] == keep["id"]


def test_cursor_pagination_is_stable_and_complete(shop):
    env, h, _ = shop
    names = {_product(env, h, f"Item {i:02d}")["name"] for i in range(7)}
    seen, cursor = [], None
    for _ in range(5):
        url = f"{API}/products?limit=3" + (f"&cursor={cursor}" if cursor else "")
        page = env.client.get(url, headers=h).json()
        seen += [p["name"] for p in page["items"]]
        cursor = page["next_cursor"]
        if not cursor:
            break
    assert len(seen) == len(set(seen)) == 7 and set(seen) == names
    assert env.client.get(f"{API}/products?cursor=garbage", headers=h).status_code == 400
    assert env.client.get(f"{API}/products?limit=1000", headers=h).status_code == 422


def test_concurrent_stock_removals_never_oversell(shop):
    env, h, _ = shop
    if not env.postgres:
        pytest.skip("needs real concurrent transactions")
    p = _product(env, h)
    v = _variant(env, h, p["id"], initial_stock=3)
    url = f"{API}/products/{p['id']}/variants/{v['id']}/stock-adjustments"
    results = []

    def take_one():
        results.append(
            env.client.post(url, headers=h, json={"delta": -1, "reason": "adjustment"}).status_code
        )

    threads = [threading.Thread(target=take_one) for _ in range(8)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert sorted(results) == [201] * 3 + [409] * 5
    assert env.rows(ProductVariant, id=v["id"])[0].stock_qty == 0
