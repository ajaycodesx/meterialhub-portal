"""Record available-stock changes without inventing legacy history."""
from alembic import op
import sqlalchemy as sa

revision = 'add_stock_movements'
down_revision = 'add_boq_bid_details'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        'stock_movements',
        sa.Column('id', sa.String(36), primary_key=True),
        sa.Column('product_id', sa.String(50), sa.ForeignKey('products.id'), nullable=False),
        sa.Column('merchant_id', sa.String(50), sa.ForeignKey('merchants.id'), nullable=True),
        sa.Column('order_id', sa.String(50), sa.ForeignKey('orders.id'), nullable=True),
        sa.Column('kind', sa.String(32), nullable=False),
        sa.Column('unit', sa.String(50), nullable=False),
        sa.Column('before_qty', sa.Integer(), nullable=True),
        sa.Column('after_qty', sa.Integer(), nullable=True),
        sa.Column('delta_qty', sa.Integer(), nullable=True),
        sa.Column('reason', sa.String(500), nullable=True),
        sa.Column('actor_id', sa.String(50), nullable=True),
        sa.Column('actor_role', sa.String(20), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint('order_id', 'product_id', 'kind', name='uq_stock_movement_order_product_kind'),
    )
    op.create_index('ix_stock_movements_product_time', 'stock_movements', ['product_id', 'created_at', 'id'])
    op.create_index('ix_stock_movements_merchant_time', 'stock_movements', ['merchant_id', 'created_at'])


def downgrade():
    if op.get_bind().execute(sa.text('SELECT 1 FROM stock_movements LIMIT 1')).first():
        raise RuntimeError('Cannot remove recorded stock movements; preserve them before downgrading.')
    op.drop_index('ix_stock_movements_merchant_time', table_name='stock_movements')
    op.drop_index('ix_stock_movements_product_time', table_name='stock_movements')
    op.drop_table('stock_movements')
