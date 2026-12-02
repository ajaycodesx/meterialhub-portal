import sqlalchemy as sa
from alembic import op

revision = "add_payment_exceptions"
down_revision = "add_private_boq_bids"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("payment_refunds", sa.Column("created_at", sa.DateTime(timezone=True)))
    op.create_table(
        "payment_exceptions",
        sa.Column("event_id", sa.String(128), sa.ForeignKey("payment_events.id"), primary_key=True),
        sa.Column("kind", sa.String(24), nullable=False),
        sa.Column("payment_id", sa.String(100), nullable=False),
        sa.Column("reference", sa.String(100), nullable=False),
        sa.Column("amount", sa.BigInteger(), nullable=False),
        sa.Column("order_id", sa.String(50), sa.ForeignKey("orders.id", ondelete="SET NULL")),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("checked_at", sa.DateTime(timezone=True)),
        sa.Column("resolved_at", sa.DateTime(timezone=True)),
    )
    op.create_index("ix_payment_exceptions_payment_id", "payment_exceptions", ["payment_id"])
    op.create_index("ix_payment_exceptions_resolved_at", "payment_exceptions", ["resolved_at"])


def downgrade():
    op.drop_table("payment_exceptions")
    op.drop_column("payment_refunds", "created_at")
