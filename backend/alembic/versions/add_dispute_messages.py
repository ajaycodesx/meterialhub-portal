"""Persist buyer and support messages separately from internal resolution notes."""
from alembic import op
import sqlalchemy as sa

revision = 'add_dispute_messages'
down_revision = 'add_damaged_stock_actions'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table('dispute_messages',
        sa.Column('id', sa.String(36), primary_key=True),
        sa.Column('dispute_id', sa.String(50), sa.ForeignKey('disputes.id'), nullable=False),
        sa.Column('sender_id', sa.String(50), sa.ForeignKey('users.id'), nullable=False),
        sa.Column('sender_role', sa.String(20), nullable=False),
        sa.Column('body', sa.Text(), nullable=False),
        sa.Column('request_key', sa.String(128), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint('dispute_id', 'sender_id', 'request_key', name='uq_dispute_message_request'),
        sa.CheckConstraint("sender_role IN ('buyer', 'admin')", name='ck_dispute_message_sender_role'),
    )
    op.create_index('ix_dispute_messages_case_time', 'dispute_messages', ['dispute_id', 'created_at', 'id'])


def downgrade():
    if op.get_bind().execute(sa.text('SELECT 1 FROM dispute_messages LIMIT 1')).first():
        raise RuntimeError('Cannot remove support messages; preserve them before downgrading.')
    op.drop_index('ix_dispute_messages_case_time', table_name='dispute_messages')
    op.drop_table('dispute_messages')
