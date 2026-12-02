from alembic import op
import sqlalchemy as sa

revision = "add_payment_reconciliation"
down_revision = "add_checkout_attempts"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table("payment_events", sa.Column("id", sa.String(128), primary_key=True))
    op.create_table(
        "payment_refunds",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("order_id", sa.String(50), sa.ForeignKey("orders.id"), nullable=False),
        sa.Column("request_key", sa.String(128), nullable=False),
        sa.Column("payment_id", sa.String(100), nullable=False),
        sa.Column("amount", sa.BigInteger(), nullable=False),
        sa.Column("status", sa.String(20), nullable=False),
        sa.Column("provider_id", sa.String(100), unique=True),
        sa.UniqueConstraint("order_id", "request_key", name="uq_payment_refund_request"),
    )


def downgrade():
    op.drop_table("payment_refunds")
    op.drop_table("payment_events")
