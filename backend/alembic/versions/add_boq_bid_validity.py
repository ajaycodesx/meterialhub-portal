"""Keep a supplier's quote validity without inventing dates for historical bids."""
from alembic import op
import sqlalchemy as sa

revision = 'add_boq_bid_validity'
down_revision = 'add_buyer_notifications'
branch_labels = None
depends_on = None


def upgrade():
    op.add_column('boq_bids', sa.Column('valid_until', sa.DateTime(timezone=True), nullable=True))


def downgrade():
    if op.get_bind().execute(sa.text('SELECT 1 FROM boq_bids WHERE valid_until IS NOT NULL LIMIT 1')).first():
        raise RuntimeError('Cannot remove recorded bid validity dates; preserve them before downgrading.')
    op.drop_column('boq_bids', 'valid_until')
