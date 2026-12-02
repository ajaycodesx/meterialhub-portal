"""Record received returns and permit more than one return per order line."""
from alembic import op
import sqlalchemy as sa

revision = 'add_return_receipts'
down_revision = 'add_stock_movements'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table('return_receipts',
        sa.Column('id', sa.String(36), primary_key=True),
        sa.Column('dispute_id', sa.String(50), sa.ForeignKey('disputes.id'), nullable=False),
        sa.Column('order_id', sa.String(50), sa.ForeignKey('orders.id'), nullable=False),
        sa.Column('order_item_id', sa.String(50), sa.ForeignKey('order_items.id'), nullable=False),
        sa.Column('product_id', sa.String(50), sa.ForeignKey('products.id'), nullable=False),
        sa.Column('merchant_id', sa.String(50), sa.ForeignKey('merchants.id'), nullable=False),
        sa.Column('quantity', sa.Integer(), nullable=False),
        sa.Column('unit', sa.String(50), nullable=False),
        sa.Column('disposition', sa.String(20), nullable=False),
        sa.Column('note', sa.String(500), nullable=False),
        sa.Column('request_key', sa.String(128), nullable=False),
        sa.Column('actor_id', sa.String(50), sa.ForeignKey('users.id'), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint('dispute_id', 'request_key', name='uq_return_receipt_dispute_key'),
        sa.CheckConstraint('quantity > 0 AND quantity <= 10000', name='ck_return_receipt_quantity'),
        sa.CheckConstraint("disposition IN ('restocked', 'damaged')", name='ck_return_receipt_disposition'),
    )
    op.create_index('ix_return_receipts_dispute_id', 'return_receipts', ['dispute_id'])
    op.create_index('ix_return_receipts_order_item', 'return_receipts', ['order_item_id'])
    with op.batch_alter_table('stock_movements') as batch:
        batch.drop_constraint('uq_stock_movement_order_product_kind', type_='unique')
        batch.add_column(sa.Column('return_receipt_id', sa.String(36), nullable=True))
        batch.create_foreign_key('fk_stock_movement_return_receipt', 'return_receipts', ['return_receipt_id'], ['id'])
        batch.create_unique_constraint('uq_stock_movement_return_receipt', ['return_receipt_id'])
    condition = sa.text("order_id IS NOT NULL AND kind IN ('reserved', 'released')")
    op.create_index('uq_stock_movement_order_reservation', 'stock_movements', ['order_id', 'product_id', 'kind'],
                    unique=True, sqlite_where=condition, postgresql_where=condition)


def downgrade():
    if op.get_bind().execute(sa.text('SELECT 1 FROM return_receipts LIMIT 1')).first():
        raise RuntimeError('Cannot remove recorded return receipts; preserve them before downgrading.')
    op.drop_index('uq_stock_movement_order_reservation', table_name='stock_movements')
    with op.batch_alter_table('stock_movements') as batch:
        batch.drop_constraint('uq_stock_movement_return_receipt', type_='unique')
        batch.drop_constraint('fk_stock_movement_return_receipt', type_='foreignkey')
        batch.drop_column('return_receipt_id')
        batch.create_unique_constraint('uq_stock_movement_order_product_kind', ['order_id', 'product_id', 'kind'])
    op.drop_index('ix_return_receipts_order_item', table_name='return_receipts')
    op.drop_index('ix_return_receipts_dispute_id', table_name='return_receipts')
    op.drop_table('return_receipts')
