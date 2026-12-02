from alembic import op
import sqlalchemy as sa

revision = 'add_product_price_history'
down_revision = 'add_buyer_billing_profile'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        'product_price_history',
        sa.Column('id', sa.String(50), primary_key=True),
        sa.Column('product_id', sa.String(50), sa.ForeignKey('products.id'), nullable=False),
        sa.Column('price', sa.String(64), nullable=False),
        sa.Column('observation', sa.String(20), nullable=False),
        sa.Column('actor_id', sa.String(50), nullable=False),
        sa.Column('observed_at', sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index('ix_product_price_history_product_time', 'product_price_history', ['product_id', 'observed_at'])


def downgrade():
    if op.get_bind().execute(sa.text('SELECT COUNT(*) FROM product_price_history')).scalar():
        raise RuntimeError('Cannot remove recorded product price history')
    op.drop_index('ix_product_price_history_product_time', table_name='product_price_history')
    op.drop_table('product_price_history')
