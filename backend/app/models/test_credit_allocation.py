from datetime import datetime, timezone

from sqlalchemy import Column, DateTime, ForeignKey, JSON, String
from app.core.database import Base


class TestCreditAllocation(Base):
    """Development-only refund allocation; never an issued credit note."""
    __tablename__ = 'test_credit_allocations'
    refund_id = Column(String(36), ForeignKey('payment_refunds.id'), primary_key=True)
    order_id = Column(String(50), ForeignKey('orders.id'), nullable=False, index=True)
    payload = Column(JSON, nullable=False)
    actor_id = Column(String(50), nullable=False)
    created_at = Column(DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))
