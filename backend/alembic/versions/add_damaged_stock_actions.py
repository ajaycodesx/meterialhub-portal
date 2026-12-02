"""Track the disposition of material received as damaged."""
from alembic import op
import sqlalchemy as sa

revision = 'add_damaged_stock_actions'
down_revision = 'add_return_receipts'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table('damaged_stock_actions',
        sa.Column('id', sa.String(36), primary_key=True),
        sa.Column('receipt_id', sa.String(36), sa.ForeignKey('return_receipts.id'), nullable=False),
        sa.Column('action', sa.String(20), nullable=False),
        sa.Column('quantity', sa.Integer(), nullable=False),
        sa.Column('note', sa.String(500), nullable=False),
        sa.Column('request_key', sa.String(128), nullable=False),
        sa.Column('actor_id', sa.String(50), sa.ForeignKey('users.id'), nullable=False),
        sa.Column('stock_movement_id', sa.String(36), sa.ForeignKey('stock_movements.id'), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint('receipt_id', 'request_key', name='uq_damage_action_receipt_key'),
        sa.UniqueConstraint('stock_movement_id', name='uq_damage_action_stock_movement'),
        sa.CheckConstraint('quantity > 0 AND quantity <= 10000', name='ck_damage_action_quantity'),
        sa.CheckConstraint("action IN ('restocked', 'disposed')", name='ck_damage_action_type'),
    )
    op.create_index('ix_damage_actions_receipt', 'damaged_stock_actions', ['receipt_id'])


def downgrade():
    if op.get_bind().execute(sa.text('SELECT 1 FROM damaged_stock_actions LIMIT 1')).first():
        raise RuntimeError('Cannot remove recorded damaged-stock actions; preserve them before downgrading.')
    op.drop_index('ix_damage_actions_receipt', table_name='damaged_stock_actions')
    op.drop_table('damaged_stock_actions')
