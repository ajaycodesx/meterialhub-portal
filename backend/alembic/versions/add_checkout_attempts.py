from alembic import op
import sqlalchemy as sa


revision = "add_checkout_attempts"
down_revision = "add_private_onboarding_documents"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "checkout_attempts",
        sa.Column("user_id", sa.String(50), sa.ForeignKey("users.id"), primary_key=True),
        sa.Column("key", sa.String(128), primary_key=True),
        sa.Column("fingerprint", sa.String(64), nullable=False),
        sa.Column("order_id", sa.String(50), sa.ForeignKey("orders.id"), unique=True),
    )


def downgrade() -> None:
    op.drop_table("checkout_attempts")
