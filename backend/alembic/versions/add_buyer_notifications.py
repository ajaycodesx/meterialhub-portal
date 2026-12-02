"""Persist buyer order updates alongside the originating transaction."""
from alembic import op
import sqlalchemy as sa

revision = 'add_buyer_notifications'
down_revision = 'add_inventory_constraints'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        'buyer_notifications',
        sa.Column('id', sa.String(36), primary_key=True),
        sa.Column('user_id', sa.String(50), sa.ForeignKey('users.id'), nullable=False),
        sa.Column('order_id', sa.String(50), sa.ForeignKey('orders.id'), nullable=False),
        sa.Column('event_type', sa.String(40), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('read_at', sa.DateTime(timezone=True), nullable=True),
        sa.UniqueConstraint('order_id', 'event_type', name='uq_buyer_notification_order_event'),
    )
    op.create_index('ix_buyer_notifications_user_created', 'buyer_notifications', ['user_id', 'created_at', 'id'])


def downgrade():
    connection = op.get_bind()
    if connection.execute(sa.text('SELECT 1 FROM buyer_notifications LIMIT 1')).first():
        raise RuntimeError('Cannot remove recorded buyer notifications; preserve them before downgrading.')
    op.drop_index('ix_buyer_notifications_user_created', table_name='buyer_notifications')
    op.drop_table('buyer_notifications')
