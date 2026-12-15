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
    "payment_reference",
    "updated_at",
)
# Tables that carry an explicit RLS policy for the API role. Tenant-owned tables use tenant_isolation,
# which applies to every role, so they need none. These tables are read before a tenant is known (sign-in,
# token refresh), so our own migrations leave RLS off and rely on restricted grants. Managed hosts such as
# Supabase switch RLS on for every new table anyway, and with no policy a role then sees nothing: sign-in
# would fail. The policy is limited to this role; the grants below it still decide what it may do.
UNSCOPED_TABLES = ("tenants", "users", "tenant_users", "refresh_sessions")
APP_POLICY_TABLES = ("enquiries", *UNSCOPED_TABLES)

# ---- the platform-admin console role -------------------------------------------------------------
# A second, separate role. The public tenant API can never create businesses, edit services or touch
# platform_admins; only the console (which requires a platform admin with two-step verification) can,
# through this role. It sees across tenants only where it must (tenant_services and audit_logs, via the
# explicit platform_access policy) and cannot read catalogue, orders, customers or messages at all.
PLATFORM_ROLE = "jasirihub_platform"
PLATFORM_GRANTS: dict[str, tuple[str, ...]] = {
    "platform_admins": (SEL,),
    "tenants": (SEL, INS),
    "tenant_services": (SEL, INS, DEL),
    "users": (SEL, INS),
    "tenant_users": (SEL, INS),
    "refresh_sessions": (SEL,),
    "audit_logs": (SEL, INS),  # append-only
}
# (table, privilege, columns): column-level grants.
PLATFORM_COLUMN_GRANTS: tuple[tuple[str, str, tuple[str, ...]], ...] = (
    (
        "platform_admins",
        UPD,
        (
            "password_hash",
            "status",
            "must_change_password",
            "failed_login_count",
            "locked_until",
            "mfa_enabled",
            "mfa_secret_enc",
            "mfa_last_step",
            "last_login_at",
        ),
    ),
    (
        "tenants",
        UPD,
        (
            "name",
            "status",
            "billing_mode",
            "payment_reference",
            "payment_confirmed_at",
            "trial_ends_at",
            "approved_at",
            "rejected_reason",
            "updated_at",
        ),
    ),
    (
        "users",
        UPD,
        (
            "password_hash",
            "status",
            "must_change_password",
            "failed_login_count",
            "locked_until",
            "mfa_enabled",
            "mfa_secret_enc",
            "mfa_last_step",
            "invite_token_hash",
            "invite_expires_at",
        ),
    ),
    ("refresh_sessions", UPD, ("revoked_at",)),
)
PLATFORM_POLICY_TABLES = ("tenant_services", "audit_logs", "platform_admins", *UNSCOPED_TABLES)
PLATFORM_ROLE_TABLES = tuple(PLATFORM_GRANTS)


def _create_or_refresh_role(cur, ident, password: str, exists: bool) -> None:
    base = "NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT CONNECTION LIMIT 20"
    if exists:
        # Managed hosts (e.g. Supabase) do not let a non-superuser admin touch role
        # attributes, not even to switch them off. An existing role therefore only gets its
        # password and limit refreshed; its attributes are verified afterwards, not assumed.
        cur.execute(
            sql.SQL("ALTER ROLE {} WITH PASSWORD {} CONNECTION LIMIT 20").format(ident, sql.Literal(password))
        )
        return
    try:
        # Be explicit that this role can never bypass row-level security...
        cur.execute(
            sql.SQL(f"CREATE ROLE {{}} WITH LOGIN PASSWORD {{}} {base} NOBYPASSRLS").format(
                ident, sql.Literal(password)
            )
        )
    except psycopg.errors.InsufficientPrivilege:
        # ...but managed hosts do not let the admin role set that attribute. A new role does not have
        # BYPASSRLS by default, and we verify that afterwards.
        cur.execute(
            sql.SQL(f"CREATE ROLE {{}} WITH LOGIN PASSWORD {{}} {base}").format(ident, sql.Literal(password))
        )


def _provision(admin_url: str, password: str, role: str, tables, columns, policy_name, policy_tables) -> str:
    if len(password) < 24:
        raise ValueError("Password must be at least 24 characters.")
    url = admin_url.replace("postgresql+psycopg://", "postgresql://", 1)
    ident = sql.Identifier(role)
    with psycopg.connect(url, autocommit=True) as conn, conn.cursor() as cur:
        cur.execute("select exists (select 1 from pg_roles where rolname = %s)", (role,))
        exists = cur.fetchone()[0]
        _create_or_refresh_role(cur, ident, password, exists)
        cur.execute(
            "select rolsuper or rolbypassrls or rolcreatedb or rolcreaterole or not rolcanlogin "
            "from pg_roles where rolname = %s",
            (role,),
        )
        if cur.fetchone()[0]:
            raise RuntimeError(f"Role {role} has unsafe attributes; refusing to continue.")
        cur.execute("select current_database()")
        db = sql.Identifier(cur.fetchone()[0])
        cur.execute(sql.SQL("GRANT CONNECT ON DATABASE {} TO {}").format(db, ident))
        cur.execute(sql.SQL("GRANT USAGE ON SCHEMA public TO {}").format(ident))
        # Start from nothing on every table so removed privileges really disappear.
        cur.execute(sql.SQL("REVOKE ALL ON ALL TABLES IN SCHEMA public FROM {}").format(ident))
        for table, privileges in tables.items():
            cur.execute(
                sql.SQL("GRANT {} ON TABLE {} TO {}").format(
                    sql.SQL(", ").join(sql.SQL(p) for p in privileges), sql.Identifier(table), ident
                )
            )
        for table, privilege, cols in columns:
            cur.execute(
                sql.SQL("GRANT {} ({}) ON TABLE {} TO {}").format(
                    sql.SQL(privilege),
                    sql.SQL(", ").join(sql.Identifier(c) for c in cols),
                    sql.Identifier(table),
                    ident,
                )
            )
        for table in policy_tables:
            t = sql.Identifier(table)
            cur.execute(sql.SQL("DROP POLICY IF EXISTS {} ON {}").format(sql.Identifier(policy_name), t))
            cur.execute(
                sql.SQL("CREATE POLICY {} ON {} FOR ALL TO {} USING (true) WITH CHECK (true)").format(
                    sql.Identifier(policy_name), t, ident
                )
            )
    return "updated" if exists else "created"


def provision(admin_url: str, password: str, role: str = ROLE) -> str:
    """Create or update the tenant-facing API role. Returns 'created' or 'updated'."""
    tables = dict(GRANTS)
    tables["tenants"] = (SEL,)
    columns = (("tenants", UPD, TENANT_UPDATABLE),)
    return _provision(admin_url, password, role, tables, columns, "app_access", APP_POLICY_TABLES)


def provision_platform(admin_url: str, password: str, role: str = PLATFORM_ROLE) -> str:
    """Create or update the platform-console role. Returns 'created' or 'updated'."""
    return _provision(
        admin_url,
        password,
        role,
        PLATFORM_GRANTS,
        PLATFORM_COLUMN_GRANTS,
        "platform_access",
        PLATFORM_POLICY_TABLES,
    )
