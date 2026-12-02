from alembic import op
import sqlalchemy as sa

revision = 'add_test_credit_allocations'
down_revision = 'add_order_tax_snapshot'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table('test_credit_allocations',
                    sa.Column('refund_id', sa.String(36), sa.ForeignKey('payment_refunds.id'), primary_key=True),
                    sa.Column('order_id', sa.String(50), sa.ForeignKey('orders.id'), nullable=False),
                    sa.Column('payload', sa.JSON(), nullable=False),
                    sa.Column('actor_id', sa.String(50), nullable=False),
                    sa.Column('created_at', sa.DateTime(timezone=True), nullable=False))
    op.create_index('ix_test_credit_allocations_order_id', 'test_credit_allocations', ['order_id'])


def downgrade():
    if op.get_bind().execute(sa.text('SELECT COUNT(*) FROM test_credit_allocations')).scalar():
        raise RuntimeError('Cannot remove recorded test credit allocations')
    op.drop_index('ix_test_credit_allocations_order_id', table_name='test_credit_allocations')
    op.drop_table('test_credit_allocations')
