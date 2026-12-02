from alembic import op
import sqlalchemy as sa

revision = 'add_promotion_history'
down_revision = 'add_test_credit_allocations'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table('promotion_history',
                    sa.Column('id', sa.String(50), primary_key=True),
                    sa.Column('deal_id', sa.String(50), nullable=False),
                    sa.Column('product_id', sa.String(50), sa.ForeignKey('products.id'), nullable=False),
                    sa.Column('deal_rate', sa.String(64), nullable=False),
                    sa.Column('min_quantity', sa.Integer(), nullable=False),
                    sa.Column('status', sa.String(20), nullable=False),
                    sa.Column('expires_at', sa.DateTime(timezone=True), nullable=True),
                    sa.Column('observation', sa.String(32), nullable=False),
                    sa.Column('actor_id', sa.String(50), nullable=False),
                    sa.Column('observed_at', sa.DateTime(timezone=True), nullable=False))
    op.create_index('ix_promotion_history_product_time', 'promotion_history', ['product_id', 'observed_at'])
    op.create_index('ix_promotion_history_deal_id', 'promotion_history', ['deal_id'])


def downgrade():
    if op.get_bind().execute(sa.text('SELECT COUNT(*) FROM promotion_history')).scalar():
        raise RuntimeError('Cannot remove recorded promotion history')
    op.drop_index('ix_promotion_history_deal_id', table_name='promotion_history')
    op.drop_index('ix_promotion_history_product_time', table_name='promotion_history')
    op.drop_table('promotion_history')
