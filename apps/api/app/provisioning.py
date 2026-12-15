"""Least-privilege PostgreSQL role for the API. Idempotent; run with the admin connection.

The API role gets only the privileges listed in GRANTS: no DDL, no DELETE except where listed, and
the audit log and stock ledger are append-only (no UPDATE/DELETE). Row-level security (migration
0004) additionally confines it to one tenant per transaction.
"""

import psycopg
from psycopg import sql

ROLE = "jasirihub_app"

SEL, INS, UPD, DEL = "SELECT", "INSERT", "UPDATE", "DELETE"
# table -> privileges the API role holds on it.
GRANTS: dict[str, tuple[str, ...]] = {
    "enquiries": (SEL, INS, UPD),
    "users": (SEL, INS, UPD),
    "tenant_users": (SEL, INS, UPD),
    "tenant_services": (SEL,),  # entitlements are granted by the platform administrator only
    "refresh_sessions": (SEL, INS, UPD),
    "products": (SEL, INS, UPD),
    "product_variants": (SEL, INS, UPD),
    "stock_movements": (SEL, INS),  # append-only ledger
    "payment_methods": (SEL, INS, UPD),
    "faq_entries": (SEL, INS, UPD, DEL),
    "delivery_zones": (SEL, INS, UPD),
    "store_locations": (SEL, INS, UPD),
    "audit_logs": (SEL, INS),  # append-only
    "whatsapp_accounts": (SEL, INS, UPD),
    "customers": (SEL, INS, UPD),
    "conversations": (SEL, INS, UPD),
    "messages": (SEL, INS, UPD),
    "conversation_state": (SEL, INS, UPD),
    "webhook_events": (SEL, INS, UPD),
    "outbox_events": (SEL, INS, UPD),
}
# tenants: read, and update only the profile columns the owner may edit (never slug/status).
TENANT_UPDATABLE = (
    "name",
    "default_language",
    "contact_phone",
    "contact_email",
    "address",
    "business_hours",
    "reservation_window_hours",
    "updated_at",
)
# Tables that carry an explicit RLS policy for the API role (RLS tables use tenant_isolation, which
# applies to every role, so they need none).
ENQUIRIES_POLICY_TABLES = ("enquiries",)


def provision(admin_url: str, password: str, role: str = ROLE) -> str:
    """Create or update the role. Returns 'created' or 'updated'."""
    if len(password) < 24:
        raise ValueError("Password must be at least 24 characters.")
    url = admin_url.replace("postgresql+psycopg://", "postgresql://", 1)
    ident = sql.Identifier(role)
    with psycopg.connect(url, autocommit=True) as conn, conn.cursor() as cur:
        cur.execute("select exists (select 1 from pg_roles where rolname = %s)", (role,))
        exists = cur.fetchone()[0]
        verb = "ALTER" if exists else "CREATE"
        base = "NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT CONNECTION LIMIT 20"
        try:
            # Be explicit that this role can never bypass row-level security...
            cur.execute(
                sql.SQL(f"{verb} ROLE {{}} WITH LOGIN PASSWORD {{}} {base} NOBYPASSRLS").format(
                    ident, sql.Literal(password)
                )
            )
        except psycopg.errors.InsufficientPrivilege:
            # ...but managed hosts (e.g. Supabase) do not let the admin role touch that attribute.
            # A new role does not have BYPASSRLS by default, and we verify that below.
            cur.execute(
                sql.SQL(f"{verb} ROLE {{}} WITH LOGIN PASSWORD {{}} {base}").format(
                    ident, sql.Literal(password)
                )
            )
        cur.execute("select rolsuper or rolbypassrls from pg_roles where rolname = %s", (role,))
        if cur.fetchone()[0]:
            raise RuntimeError(f"Role {role} can bypass row-level security; refusing to continue.")
        cur.execute("select current_database()")
        db = sql.Identifier(cur.fetchone()[0])
        cur.execute(sql.SQL("GRANT CONNECT ON DATABASE {} TO {}").format(db, ident))
        cur.execute(sql.SQL("GRANT USAGE ON SCHEMA public TO {}").format(ident))
        # Start from nothing on every table so removed privileges really disappear.
        cur.execute(sql.SQL("REVOKE ALL ON ALL TABLES IN SCHEMA public FROM {}").format(ident))
        for table, privileges in GRANTS.items():
            cur.execute(
                sql.SQL("GRANT {} ON TABLE {} TO {}").format(
                    sql.SQL(", ").join(sql.SQL(p) for p in privileges), sql.Identifier(table), ident
                )
            )
        cur.execute(sql.SQL("GRANT SELECT ON TABLE tenants TO {}").format(ident))
        cur.execute(
            sql.SQL("GRANT UPDATE ({}) ON TABLE tenants TO {}").format(
                sql.SQL(", ").join(sql.Identifier(c) for c in TENANT_UPDATABLE), ident
            )
        )
        for table in ENQUIRIES_POLICY_TABLES:
            t = sql.Identifier(table)
            cur.execute(sql.SQL("DROP POLICY IF EXISTS app_access ON {}").format(t))
            cur.execute(
                sql.SQL("CREATE POLICY app_access ON {} FOR ALL TO {} USING (true) WITH CHECK (true)").format(
                    t, ident
                )
            )
    return "updated" if exists else "created"
