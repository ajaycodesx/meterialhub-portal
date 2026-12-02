from alembic import op
import sqlalchemy as sa

revision = "add_gateway_recheck"
down_revision = "add_payment_reconciliation"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("orders", sa.Column("payment_checked_at", sa.DateTime(timezone=True)))
    op.add_column("orders", sa.Column("gateway_create_started_at", sa.DateTime(timezone=True)))
    op.add_column("payment_refunds", sa.Column("checked_at", sa.DateTime(timezone=True)))
    op.create_index("ix_orders_payment_checked_at", "orders", ["payment_checked_at"])
    op.create_index("ix_payment_refunds_checked_at", "payment_refunds", ["checked_at"])


def downgrade():
    op.drop_index("ix_orders_payment_checked_at", table_name="orders")
    op.drop_index("ix_payment_refunds_checked_at", table_name="payment_refunds")
    op.drop_column("orders", "payment_checked_at")
    op.drop_column("orders", "gateway_create_started_at")
    op.drop_column("payment_refunds", "checked_at")
