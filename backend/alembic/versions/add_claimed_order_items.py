import sqlalchemy as sa
from alembic import op

revision = "add_claimed_order_items"
down_revision = "link_dispute_refunds"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("disputes", sa.Column("claimed_items", sa.JSON(), nullable=True))


def downgrade():
    op.drop_column("disputes", "claimed_items")
