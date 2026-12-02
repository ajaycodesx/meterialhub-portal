"""add_platform_tables

Moves admin settings, message templates, disputes and delivery OTP codes out of
server memory into the database, and adds a per-user token version so signing
out invalidates previously issued tokens.

Revision ID: add_platform_tables
Revises: e6382cf823eb
Create Date: 2026-11-11 10:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = 'add_platform_tables'
down_revision: Union[str, Sequence[str], None] = 'e6382cf823eb'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table(
        'platform_settings',
        sa.Column('key', sa.String(length=100), primary_key=True),
        sa.Column('value', sa.JSON(), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=True),
    )

    op.create_table(
        'notification_templates',
        sa.Column('template_id', sa.String(length=100), primary_key=True),
        sa.Column('name', sa.String(length=150), nullable=False),
        sa.Column('channel', sa.String(length=50), nullable=False),
        sa.Column('subject', sa.String(length=255), nullable=True),
        sa.Column('body_text', sa.Text(), nullable=False),
        sa.Column('is_active', sa.Boolean(), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=True),
    )

    op.create_table(
        'disputes',
        sa.Column('id', sa.String(length=50), primary_key=True),
        sa.Column('order_id', sa.String(length=50), sa.ForeignKey('orders.id'), nullable=False),
        sa.Column('raised_by', sa.String(length=50), sa.ForeignKey('users.id'), nullable=False),
        sa.Column('issue_type', sa.String(length=100), nullable=False),
        sa.Column('description', sa.Text(), nullable=False),
        sa.Column('status', sa.String(length=40), nullable=False),
        sa.Column('resolution_notes', sa.Text(), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index('ix_disputes_id', 'disputes', ['id'])
    op.create_index('ix_disputes_order_id', 'disputes', ['order_id'])
    op.create_index('ix_disputes_raised_by', 'disputes', ['raised_by'])
    op.create_index('ix_disputes_status', 'disputes', ['status'])

    op.create_table(
        'otp_codes',
        sa.Column('identifier', sa.String(length=100), primary_key=True),
        sa.Column('otp', sa.String(length=10), nullable=False),
        sa.Column('purpose', sa.String(length=50), nullable=False),
        sa.Column('expires_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('attempts', sa.Integer(), nullable=False),
        sa.Column('extra', sa.JSON(), nullable=True),
    )
    op.create_index('ix_otp_codes_expires_at', 'otp_codes', ['expires_at'])

    with op.batch_alter_table('users') as batch_op:
        batch_op.add_column(sa.Column('token_version', sa.Integer(), nullable=False, server_default='0'))

    with op.batch_alter_table('orders') as batch_op:
        batch_op.add_column(sa.Column('rating', sa.Integer(), nullable=True))
        batch_op.add_column(sa.Column('review_text', sa.String(length=1000), nullable=True))


def downgrade() -> None:
    """Downgrade schema."""
    with op.batch_alter_table('orders') as batch_op:
        batch_op.drop_column('review_text')
        batch_op.drop_column('rating')

    with op.batch_alter_table('users') as batch_op:
        batch_op.drop_column('token_version')

    op.drop_index('ix_otp_codes_expires_at', table_name='otp_codes')
    op.drop_table('otp_codes')

    op.drop_index('ix_disputes_status', table_name='disputes')
    op.drop_index('ix_disputes_raised_by', table_name='disputes')
    op.drop_index('ix_disputes_order_id', table_name='disputes')
    op.drop_index('ix_disputes_id', table_name='disputes')
    op.drop_table('disputes')

    op.drop_table('notification_templates')
    op.drop_table('platform_settings')
