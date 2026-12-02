from datetime import datetime, timezone

from sqlalchemy import Column, DateTime, ForeignKey, String
from app.core.database import Base


class BuyerBillingProfile(Base):
    """A buyer's current billing identity; past orders do not reference this mutable row."""
    __tablename__ = 'buyer_billing_profiles'

    user_id = Column(String(50), ForeignKey('users.id'), primary_key=True)
    legal_name = Column(String(150), nullable=False)
    gstin = Column(String(15), nullable=True)
    address = Column(String(255), nullable=False)
    state_name = Column(String(80), nullable=False)
    state_code = Column(String(2), nullable=False)
    pincode = Column(String(6), nullable=False)
    updated_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc),
                        onupdate=lambda: datetime.now(timezone.utc), nullable=False)
