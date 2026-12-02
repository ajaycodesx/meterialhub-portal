import sqlalchemy as sa
from alembic import op

revision = "link_dispute_refunds"
down_revision = "add_payment_exceptions"
branch_labels = None
depends_on = None


def upgrade():
    with op.batch_alter_table("payment_refunds") as batch:
        batch.add_column(sa.Column("dispute_id", sa.String(50), nullable=True))
        batch.create_foreign_key("fk_payment_refunds_dispute", "disputes", ["dispute_id"], ["id"])
        batch.create_index("ix_payment_refunds_dispute_id", ["dispute_id"])


def downgrade():
    with op.batch_alter_table("payment_refunds") as batch:
        batch.drop_index("ix_payment_refunds_dispute_id")
        batch.drop_constraint("fk_payment_refunds_dispute", type_="foreignkey")
        batch.drop_column("dispute_id")
