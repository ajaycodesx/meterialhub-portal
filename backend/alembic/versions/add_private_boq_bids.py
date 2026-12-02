from alembic import op
import sqlalchemy as sa

revision = "add_private_boq_bids"
down_revision = "add_cash_movements"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("boq_quotes", sa.Column("accepted_bid_id", sa.String(32)))
    op.create_table(
        "boq_invitations",
        sa.Column("quote_id", sa.String(50), sa.ForeignKey("boq_quotes.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("merchant_id", sa.String(50), sa.ForeignKey("merchants.id", ondelete="CASCADE"), primary_key=True),
    )
    op.create_index("ix_boq_invitations_merchant_id", "boq_invitations", ["merchant_id"])
    op.create_table(
        "boq_attachments",
        sa.Column("quote_id", sa.String(50), sa.ForeignKey("boq_quotes.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("content", sa.LargeBinary(), nullable=False),
    )
    op.create_table(
        "boq_bids",
        sa.Column("id", sa.String(32), primary_key=True),
        sa.Column("quote_id", sa.String(50), sa.ForeignKey("boq_quotes.id", ondelete="CASCADE"), nullable=False),
        sa.Column("merchant_id", sa.String(50), sa.ForeignKey("merchants.id"), nullable=False),
        sa.Column("amount_paise", sa.BigInteger(), nullable=False),
        sa.Column("notes", sa.String(1000)),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_boq_bids_quote_id", "boq_bids", ["quote_id"])


def downgrade():
    op.drop_column("boq_quotes", "accepted_bid_id")
    op.drop_table("boq_bids")
    op.drop_table("boq_attachments")
    op.drop_table("boq_invitations")
