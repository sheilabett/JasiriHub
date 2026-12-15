"""row level security for tenant-owned tables (PostgreSQL only)

Every statement against these tables is restricted to the tenant in the transaction setting
`app.tenant_id` (set by the API from the authenticated user's membership). If the setting is absent
the policy matches nothing, so a missing tenant context fails closed.

Not covered, by design: users, tenant_users, tenants and refresh_sessions are read before a tenant
is known (sign-in, token refresh), so they are protected by explicit application filters and by
restricted grants instead. The migration/owner role bypasses RLS; the API role does not.

Revision ID: 0004
Revises: 0003
"""

from alembic import op

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None

TENANT_TABLES = [
    "products",
    "product_variants",
    "stock_movements",
    "payment_methods",
    "faq_entries",
    "delivery_zones",
    "store_locations",
    "audit_logs",
    "tenant_services",
]
CONDITION = "tenant_id = nullif(current_setting('app.tenant_id', true), '')"


def upgrade() -> None:
    if op.get_bind().dialect.name != "postgresql":
        return
    for table in TENANT_TABLES:
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(
            f"CREATE POLICY tenant_isolation ON {table} FOR ALL USING ({CONDITION}) WITH CHECK ({CONDITION})"
        )


def downgrade() -> None:
    if op.get_bind().dialect.name != "postgresql":
        return
    for table in TENANT_TABLES:
        op.execute(f"DROP POLICY IF EXISTS tenant_isolation ON {table}")
        op.execute(f"ALTER TABLE {table} DISABLE ROW LEVEL SECURITY")
