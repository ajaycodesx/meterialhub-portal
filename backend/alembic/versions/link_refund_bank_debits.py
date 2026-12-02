from alembic import op
import sqlalchemy as sa

revision = "link_refund_bank_debits"
down_revision = "add_settlement_ledger"
branch_labels = None
depends_on = None


def upgrade():
    with op.batch_alter_table("settlement_entries") as batch:
        batch.add_column(sa.Column("refund_id", sa.String(36)))
        batch.create_foreign_key("fk_settlement_entries_refund", "payment_refunds", ["refund_id"], ["id"])
    op.create_index("ix_settlement_entries_refund_id", "settlement_entries", ["refund_id"])
    debit = sa.text("kind = 'refund_bank_debit'")
    op.create_index(
        "uq_settlement_refund_debit_reference", "settlement_entries", ["reference"], unique=True,
        sqlite_where=debit, postgresql_where=debit,
    )


def downgrade():
    # Keep recorded bank debits in the ledger when reverting the application version.
    op.drop_index("uq_settlement_refund_debit_reference", table_name="settlement_entries")
    op.drop_index("ix_settlement_entries_refund_id", table_name="settlement_entries")
    with op.batch_alter_table("settlement_entries") as batch:
        batch.drop_constraint("fk_settlement_entries_refund", type_="foreignkey")
        batch.drop_column("refund_id")
