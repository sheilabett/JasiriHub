"""row level security for WhatsApp tenant data (PostgreSQL only)

Covered: customers, conversations, messages, conversation_state.
Deliberately not covered: whatsapp_accounts (routing lookup before the tenant is known),
webhook_events and outbox_events (platform queues the worker drains across tenants). Those carry
tenant_id and are never exposed through tenant-facing endpoints; the worker sets the tenant context
before touching any tenant data.

Revision ID: 0006
Revises: 0005
"""

from alembic import op

revision = "0006"
down_revision = "0005"
branch_labels = None
depends_on = None

TABLES = ["customers", "conversations", "messages", "conversation_state"]
CONDITION = "tenant_id = nullif(current_setting('app.tenant_id', true), '')"


def upgrade() -> None:
    if op.get_bind().dialect.name != "postgresql":
        return
    for table in TABLES:
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(
            f"CREATE POLICY tenant_isolation ON {table} FOR ALL USING ({CONDITION}) WITH CHECK ({CONDITION})"
        )


def downgrade() -> None:
    if op.get_bind().dialect.name != "postgresql":
        return
    for table in TABLES:
        op.execute(f"DROP POLICY IF EXISTS tenant_isolation ON {table}")
        op.execute(f"ALTER TABLE {table} DISABLE ROW LEVEL SECURITY")
