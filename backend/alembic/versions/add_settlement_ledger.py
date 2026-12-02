from alembic import op
import sqlalchemy as sa

revision = "add_settlement_ledger"
down_revision = "add_claimed_order_items"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "settlement_terms",
        sa.Column("order_id", sa.String(50), sa.ForeignKey("orders.id"), primary_key=True),
        sa.Column("merchant_id", sa.String(50), sa.ForeignKey("merchants.id"), nullable=False),
        sa.Column("gross_paise", sa.BigInteger(), nullable=False),
        sa.Column("materials_paise", sa.BigInteger(), nullable=False),
        sa.Column("freight_paise", sa.BigInteger(), nullable=False),
        sa.Column("estimated_tax_paise", sa.BigInteger(), nullable=False),
        sa.Column("driver_fare_paise", sa.BigInteger(), nullable=False),
        sa.Column("commission_bps", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_settlement_terms_merchant_id", "settlement_terms", ["merchant_id"])
    op.create_table(
        "settlement_entries",
        sa.Column("source_key", sa.String(155), primary_key=True),
        sa.Column("order_id", sa.String(50), sa.ForeignKey("orders.id"), nullable=False),
        sa.Column("kind", sa.String(24), nullable=False),
        sa.Column("amount_paise", sa.BigInteger(), nullable=False),
        sa.Column("vendor_paise", sa.BigInteger(), nullable=False),
        sa.Column("driver_paise", sa.BigInteger(), nullable=False),
        sa.Column("commission_paise", sa.BigInteger(), nullable=False),
        sa.Column("driver_id", sa.String(50), sa.ForeignKey("users.id")),
        sa.Column("reference", sa.String(128)),
        sa.Column("actor_id", sa.String(50)),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_settlement_entries_order_created", "settlement_entries", ["order_id", "created_at"])
    op.create_index("ix_settlement_entries_driver_created", "settlement_entries", ["driver_id", "created_at"])
    op.create_table(
        "settlement_payees",
        sa.Column("kind", sa.String(8), primary_key=True),
        sa.Column("party_id", sa.String(50), primary_key=True),
        sa.Column("account_last_four", sa.String(4), nullable=False),
        sa.Column("verification_reference", sa.String(128), nullable=False),
        sa.Column("verified_by", sa.String(50), nullable=False),
        sa.Column("verified_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_table(
        "settlement_payouts",
        sa.Column("id", sa.String(32), primary_key=True),
        sa.Column("kind", sa.String(8), nullable=False),
        sa.Column("party_id", sa.String(50), nullable=False),
        sa.Column("request_key", sa.String(128), nullable=False),
        sa.Column("amount_paise", sa.BigInteger(), nullable=False),
        sa.Column("account_last_four", sa.String(4), nullable=False),
        sa.Column("verification_reference", sa.String(128), nullable=False),
        sa.Column("state", sa.String(12), nullable=False),
        sa.Column("requested_by", sa.String(50), nullable=False),
        sa.Column("approved_by", sa.String(50)),
        sa.Column("paid_reference", sa.String(128), unique=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("amount_paise > 0", name="ck_settlement_payout_positive"),
        sa.UniqueConstraint("kind", "party_id", "request_key", name="uq_settlement_payout_request"),
    )
    op.create_index("ix_settlement_payout_party", "settlement_payouts", ["kind", "party_id", "created_at"])
    # Import observed money movements. Historic orders have no confirmed commission snapshot.
    op.execute("""
        INSERT INTO settlement_entries
            (source_key, order_id, kind, amount_paise, vendor_paise, driver_paise, commission_paise, reference, created_at)
        SELECT 'capture:' || id, id, 'capture', CAST(ROUND(grand_total * 100) AS BIGINT), 0, 0, 0, payment_id,
               COALESCE(paid_at, CURRENT_TIMESTAMP)
        FROM orders WHERE payment_id IS NOT NULL AND payment_mode = 'Online Payment (Razorpay)'
    """)
    op.execute("""
        INSERT INTO settlement_entries
            (source_key, order_id, kind, amount_paise, vendor_paise, driver_paise, commission_paise, reference, created_at)
        SELECT 'refund:' || id, order_id, 'refund', -amount, 0, 0, 0, provider_id, CURRENT_TIMESTAMP
        FROM payment_refunds WHERE status = 'processed'
    """)
    op.execute("""
        INSERT INTO settlement_entries
            (source_key, order_id, kind, amount_paise, vendor_paise, driver_paise, commission_paise, driver_id, reference, actor_id, created_at)
        SELECT 'cash_' || kind || ':' || id, order_id, 'cash_' || kind, amount_paise,
               0, 0, 0, driver_id, reference, actor_id, created_at FROM cash_movements
    """)


def downgrade():
    op.drop_table("settlement_payouts")
    op.drop_table("settlement_payees")
    op.drop_table("settlement_entries")
    op.drop_table("settlement_terms")
