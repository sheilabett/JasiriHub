"""self-serve signup: plan, billing mode, payment reference and trial window on tenants

A business that signs up itself starts as `pending` with no services. Approval grants the plan's services;
a trial runs for a fixed time from approval and is enforced by the clock on each request.

Revision ID: 0009
Revises: 0008
"""

from alembic import op
import sqlalchemy as sa

revision = "0009"
down_revision = "0008"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("tenants", sa.Column("plan", sa.String(length=20), nullable=True))
    op.add_column("tenants", sa.Column("billing_mode", sa.String(length=10), nullable=True))
    op.add_column("tenants", sa.Column("payment_reference", sa.String(length=100), nullable=True))
    op.add_column("tenants", sa.Column("payment_confirmed_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("tenants", sa.Column("trial_ends_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("tenants", sa.Column("approved_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("tenants", sa.Column("rejected_reason", sa.String(length=300), nullable=True))


def downgrade() -> None:
    for column in (
        "rejected_reason",
        "approved_at",
        "trial_ends_at",
        "payment_confirmed_at",
        "payment_reference",
        "billing_mode",
        "plan",
    ):
        op.drop_column("tenants", column)
