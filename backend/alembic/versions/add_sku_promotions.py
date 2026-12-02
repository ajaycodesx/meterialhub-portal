from alembic import op
import sqlalchemy as sa


revision = "add_sku_promotions"
down_revision = "add_platform_tables"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("deals") as batch:
        batch.add_column(sa.Column("product_id", sa.String(length=50)))
        batch.add_column(sa.Column("min_quantity", sa.Integer()))
        batch.add_column(sa.Column("expires_at", sa.DateTime(timezone=True)))
        batch.create_foreign_key("fk_deals_product_id", "products", ["product_id"], ["id"], ondelete="SET NULL")
        batch.create_index("ix_deals_product_id", ["product_id"])


def downgrade() -> None:
    with op.batch_alter_table("deals") as batch:
        batch.drop_index("ix_deals_product_id")
        batch.drop_constraint("fk_deals_product_id", type_="foreignkey")
        batch.drop_column("expires_at")
        batch.drop_column("min_quantity")
        batch.drop_column("product_id")
