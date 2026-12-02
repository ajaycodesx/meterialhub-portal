import uuid
from datetime import datetime, timezone

from sqlalchemy import Column, DateTime, ForeignKey, Index, String, UniqueConstraint

from app.core.database import Base


class BuyerNotification(Base):
    """Durable, buyer-owned order updates; no delivery or payment secrets are stored."""

    __tablename__ = 'buyer_notifications'
    __table_args__ = (
        UniqueConstraint('order_id', 'event_type', name='uq_buyer_notification_order_event'),
        Index('ix_buyer_notifications_user_created', 'user_id', 'created_at', 'id'),
    )

    id = Column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    user_id = Column(String(50), ForeignKey('users.id'), nullable=False)
    order_id = Column(String(50), ForeignKey('orders.id'), nullable=False)
    event_type = Column(String(40), nullable=False)
    created_at = Column(DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))
    read_at = Column(DateTime(timezone=True), nullable=True)
