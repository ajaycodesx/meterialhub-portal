from alembic import op
import sqlalchemy as sa

revision = 'add_buyer_billing_profile'
down_revision = 'link_refund_bank_debits'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        'buyer_billing_profiles',
        sa.Column('user_id', sa.String(50), sa.ForeignKey('users.id'), primary_key=True),
        sa.Column('legal_name', sa.String(150), nullable=False),
        sa.Column('gstin', sa.String(15), nullable=True),
        sa.Column('address', sa.String(255), nullable=False),
        sa.Column('state_name', sa.String(80), nullable=False),
        sa.Column('state_code', sa.String(2), nullable=False),
        sa.Column('pincode', sa.String(6), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
    )


def downgrade():
    if op.get_bind().execute(sa.text('SELECT COUNT(*) FROM buyer_billing_profiles')).scalar():
        raise RuntimeError('Cannot remove buyer billing profiles while records exist')
    op.drop_table('buyer_billing_profiles')
