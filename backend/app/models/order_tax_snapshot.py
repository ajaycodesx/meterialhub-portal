from datetime import datetime, timezone

from sqlalchemy import Column, DateTime, ForeignKey, JSON, String
from app.core.database import Base


class OrderTaxSnapshot(Base):
    """Unverified checkout-time inputs, preserved separately from a tax invoice."""
    __tablename__ = 'order_tax_snapshots'
    order_id = Column(String(50), ForeignKey('orders.id'), primary_key=True)
    payload = Column(JSON, nullable=False)
    created_at = Column(DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))
