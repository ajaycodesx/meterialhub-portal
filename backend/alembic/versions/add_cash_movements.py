from alembic import op
import sqlalchemy as sa

revision = "add_cash_movements"
down_revision = "add_gateway_recheck"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "cash_movements",
        sa.Column("id", sa.String(32), primary_key=True),
        sa.Column("order_id", sa.String(50), sa.ForeignKey("orders.id"), nullable=False),
        sa.Column("driver_id", sa.String(50), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("actor_id", sa.String(50), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("kind", sa.String(20), nullable=False),
        sa.Column("amount_paise", sa.BigInteger(), nullable=False),
        sa.Column("request_key", sa.String(128), nullable=False),
        sa.Column("reference", sa.String(128)),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("amount_paise > 0", name="ck_cash_movement_positive_amount"),
        sa.CheckConstraint("kind IN ('collection', 'remittance')", name="ck_cash_movement_kind"),
        sa.UniqueConstraint("order_id", "kind", "request_key", name="uq_cash_movement_request"),
    )
    op.create_index("ix_cash_movements_order_id", "cash_movements", ["order_id"])
    op.create_index("ix_cash_movements_driver_id", "cash_movements", ["driver_id"])


def downgrade():
    op.drop_table("cash_movements")
