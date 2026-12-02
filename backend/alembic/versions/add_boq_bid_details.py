"""Store optional itemised supplier quote terms without altering old bids."""
from alembic import op
import sqlalchemy as sa

revision = 'add_boq_bid_details'
down_revision = 'add_boq_bid_validity'
branch_labels = None
depends_on = None


def upgrade():
    op.add_column('boq_bids', sa.Column('detailed_terms', sa.JSON(none_as_null=True), nullable=True))


def downgrade():
    if op.get_bind().execute(sa.text('SELECT 1 FROM boq_bids WHERE detailed_terms IS NOT NULL LIMIT 1')).first():
        raise RuntimeError('Cannot remove recorded quote details; preserve them before downgrading.')
    op.drop_column('boq_bids', 'detailed_terms')
