from alembic import op
import sqlalchemy as sa

revision = 'add_order_tax_snapshot'
down_revision = 'add_product_price_history'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table('order_tax_snapshots',
                    sa.Column('order_id', sa.String(50), sa.ForeignKey('orders.id'), primary_key=True),
                    sa.Column('payload', sa.JSON(), nullable=False),
                    sa.Column('created_at', sa.DateTime(timezone=True), nullable=False))


def downgrade():
    if op.get_bind().execute(sa.text('SELECT COUNT(*) FROM order_tax_snapshots')).scalar():
        raise RuntimeError('Cannot remove saved order tax snapshots')
    op.drop_table('order_tax_snapshots')
