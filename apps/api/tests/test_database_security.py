"""PostgreSQL-only: the database itself enforces tenant isolation and least privilege.

These bypass the API on purpose, to prove protection holds even if application code had a bug.
Run with TEST_PG_ADMIN_URL set (see conftest).
"""

import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session

from app.db import set_tenant_context
from app.models import AuditLog, Product, ProductVariant, StockMovement, Tenant


@pytest.fixture()
def pg(env):
    if not env.postgres:
        pytest.skip("PostgreSQL only")
    ids = {}
    for slug in ("shop-a", "shop-b"):
        ids[slug] = env.tenant(slug)
        with env.admin() as db:
            p = Product(tenant_id=ids[slug], name=f"{slug} product")
            db.add(p)
            db.flush()
            v = ProductVariant(tenant_id=ids[slug], product_id=p.id, price=10, stock_qty=3)
            db.add(v)
            db.flush()
            db.add(
                StockMovement(
                    tenant_id=ids[slug], variant_id=v.id, delta=3, quantity_after=3, reason="opening"
                )
            )
            db.add(AuditLog(tenant_id=ids[slug], action="seed"))
            db.commit()
    return env, ids


def _app_session(env, tenant_id=None) -> Session:
    s = Session(env.app_engine)
    if tenant_id:
        set_tenant_context(s, tenant_id)
    return s


def test_without_a_tenant_context_the_app_role_sees_nothing(pg):
    env, _ = pg
    with _app_session(env) as s:
        for table in ("products", "product_variants", "stock_movements", "audit_logs", "tenant_services"):
            assert s.execute(text(f"select count(*) from {table}")).scalar() == 0, table


def test_with_a_tenant_context_only_that_tenants_rows_are_visible(pg):
    env, ids = pg
    with _app_session(env, ids["shop-a"]) as s:
        names = s.execute(text("select name from products")).scalars().all()
        assert names == ["shop-a product"]
        # a query that forgot its WHERE tenant_id filter is still contained
        assert s.execute(text("select count(*) from product_variants")).scalar() == 1


def test_cannot_write_into_another_tenant(pg):
    env, ids = pg
    with _app_session(env, ids["shop-a"]) as s:
        with pytest.raises(DBAPIError):
            s.execute(
                text(
                    "insert into products (id, tenant_id, name, active, created_at, updated_at) "
                    "values ('x1', :t, 'smuggled', true, now(), now())"
                ),
                {"t": ids["shop-b"]},
            )
        s.rollback()
        # and cannot modify or delete rows that belong to someone else
        updated = s.execute(
            text("update products set name='hacked' where tenant_id = :t"), {"t": ids["shop-b"]}
        )
        assert updated.rowcount == 0
    with env.admin() as db:
        assert db.query(Product).filter_by(tenant_id=ids["shop-b"]).one().name == "shop-b product"


def test_tenant_context_does_not_leak_between_transactions_on_pooled_connections(pg):
    env, ids = pg
    with _app_session(env, ids["shop-a"]) as s:
        assert s.execute(text("select count(*) from products")).scalar() == 1
    with _app_session(env) as s:  # fresh session on the pool, no context
        assert s.execute(text("select count(*) from products")).scalar() == 0


@pytest.mark.parametrize(
    "statement",
    [
        "update audit_logs set action='tampered'",
        "delete from audit_logs",
        "update stock_movements set delta = 99",
        "delete from stock_movements",
        "delete from products",
        "delete from product_variants",
        "update tenants set status = 'suspended'",
        "update tenants set slug = 'hijack'",
        "insert into tenants (id, name, slug, status, currency, timezone, default_language, "
        "reservation_window_hours, created_at, updated_at) values ('t9','x','x9','active','KES','UTC','en',24,now(),now())",
        "insert into tenant_services (id, tenant_id, service_key, enabled_at) values ('s9', :t, 'orders', now())",
        "create table pwned (id int)",
        "drop table products",
        "alter table products add column evil int",
    ],
)
def test_app_role_privileges_are_least_privilege(pg, statement):
    env, ids = pg
    with _app_session(env, ids["shop-a"]) as s:
        with pytest.raises(DBAPIError) as err:
            s.execute(text(statement), {"t": ids["shop-a"]})
        assert "permission denied" in str(err.value) or "must be owner" in str(err.value)


def test_app_role_can_still_update_the_owner_editable_tenant_profile(pg):
    env, ids = pg
    with _app_session(env, ids["shop-a"]) as s:
        s.execute(text("update tenants set business_hours = 'Mon-Sat' where id = :t"), {"t": ids["shop-a"]})
        s.commit()
    with env.admin() as db:
        assert db.get(Tenant, ids["shop-a"]).business_hours == "Mon-Sat"


def test_app_role_cannot_bypass_rls(pg):
    env, _ = pg
    with Session(env.app_engine) as s:
        row = s.execute(
            text("select rolsuper, rolbypassrls, rolcreaterole from pg_roles where rolname = current_user")
        ).one()
        assert tuple(row) == (False, False, False)


def test_whatsapp_tenant_tables_are_isolated_by_rls(pg):
    env, ids = pg
    from app.models import Conversation, ConversationState, Customer, Message

    with env.admin() as db:
        for slug, tid in ids.items():
            c = Customer(tenant_id=tid, phone_e164=f"+2547000000{slug[-1] == 'a' and 1 or 2}")
            db.add(c)
            db.flush()
            conv = Conversation(tenant_id=tid, customer_id=c.id)
            db.add(conv)
            db.flush()
            db.add(
                Message(tenant_id=tid, conversation_id=conv.id, direction="in", sender="customer", body=slug)
            )
            db.add(ConversationState(tenant_id=tid, conversation_id=conv.id, context={}))
        db.commit()
    for table in ("customers", "conversations", "messages", "conversation_state"):
        with _app_session(env) as s:
            assert s.execute(text(f"select count(*) from {table}")).scalar() == 0, table
        with _app_session(env, ids["shop-a"]) as s:
            assert s.execute(text(f"select count(*) from {table}")).scalar() == 1, table
    with _app_session(env, ids["shop-a"]) as s:
        assert s.execute(text("select body from messages")).scalars().all() == ["shop-a"]
        assert (
            s.execute(
                text("update messages set body='x' where tenant_id = :t"), {"t": ids["shop-b"]}
            ).rowcount
            == 0
        )


@pytest.mark.parametrize(
    "statement",
    [
        "delete from webhook_events",
        "delete from outbox_events",
        "delete from messages",
        "delete from customers",
        "delete from conversations",
        "delete from whatsapp_accounts",
    ],
)
def test_whatsapp_tables_are_never_deletable_by_the_app_role(pg, statement):
    env, ids = pg
    with _app_session(env, ids["shop-a"]) as s:
        with pytest.raises(DBAPIError) as err:
            s.execute(text(statement))
        assert "permission denied" in str(err.value)


def test_roles_can_read_the_unscoped_tables_when_the_host_enables_rls_on_every_table(pg):
    """Supabase switches RLS on for every new table. Sign-in and the console must still work there.

    Without an explicit policy for each role these reads return nothing, and every login would fail
    with "invalid credentials" even for a correct password.
    """
    env, ids = pg
    env.user("shop-a", "owner@shop-a.example.com")
    env.platform_admin("admin@jasiri.example.com")
    with Session(env.app_engine) as s:
        assert s.execute(text("select count(*) from tenants")).scalar() == 2
        assert s.execute(text("select count(*) from users")).scalar() == 1
        assert s.execute(text("select count(*) from tenant_users")).scalar() == 1
    with Session(env.platform_engine) as s:
        assert s.execute(text("select count(*) from platform_admins")).scalar() == 1
        assert s.execute(text("select count(*) from tenants")).scalar() == 2
        assert s.execute(text("select count(*) from users")).scalar() == 1


def test_the_unscoped_table_policies_do_not_widen_what_the_roles_may_do(pg):
    env, _ = pg
    with Session(env.app_engine) as s:
        with pytest.raises(DBAPIError):
            s.execute(text("select count(*) from platform_admins"))
    with Session(env.platform_engine) as s:
        with pytest.raises(DBAPIError):
            s.execute(text("select count(*) from products"))
