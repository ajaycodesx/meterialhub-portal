from alembic import op
import sqlalchemy as sa


revision = "add_private_onboarding_documents"
down_revision = "add_sku_promotions"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "onboarding_documents",
        sa.Column("id", sa.String(length=32), primary_key=True),
        sa.Column("user_id", sa.String(length=50), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("extension", sa.String(length=5), nullable=False),
        sa.Column("content", sa.LargeBinary(), nullable=False),
    )
    op.create_index("ix_onboarding_documents_user_id", "onboarding_documents", ["user_id"])


def downgrade() -> None:
    op.drop_index("ix_onboarding_documents_user_id", table_name="onboarding_documents")
    op.drop_table("onboarding_documents")
