"""enable row level security on enquiries (PostgreSQL only)

Hosted platforms such as Supabase expose public-schema tables through an HTTP data API.
With RLS enabled and no policies, that API (anon/authenticated roles) can read nothing.
The application connects as the table owner, which is not subject to RLS.

Revision ID: 0002
Revises: 0001
"""

from alembic import op

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    if op.get_bind().dialect.name == "postgresql":
        op.execute("ALTER TABLE enquiries ENABLE ROW LEVEL SECURITY")


def downgrade() -> None:
    if op.get_bind().dialect.name == "postgresql":
        op.execute("ALTER TABLE enquiries DISABLE ROW LEVEL SECURITY")
