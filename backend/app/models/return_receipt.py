import uuid
from datetime import datetime, timezone

from sqlalchemy import CheckConstraint, Column, DateTime, ForeignKey, Index, Integer, String, UniqueConstraint

from app.core.database import Base


class ReturnReceipt(Base):
    """An administrator's record of physically received, claimed goods."""
    __tablename__ = 'return_receipts'
    __table_args__ = (
        UniqueConstraint('dispute_id', 'request_key', name='uq_return_receipt_dispute_key'),
        CheckConstraint('quantity > 0 AND quantity <= 10000', name='ck_return_receipt_quantity'),
        CheckConstraint("disposition IN ('restocked', 'damaged')", name='ck_return_receipt_disposition'),
        Index('ix_return_receipts_order_item', 'order_item_id'),
    )

    id = Column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    dispute_id = Column(String(50), ForeignKey('disputes.id'), nullable=False, index=True)
    order_id = Column(String(50), ForeignKey('orders.id'), nullable=False)
    order_item_id = Column(String(50), ForeignKey('order_items.id'), nullable=False)
    product_id = Column(String(50), ForeignKey('products.id'), nullable=False)
    merchant_id = Column(String(50), ForeignKey('merchants.id'), nullable=False)
    quantity = Column(Integer, nullable=False)
    unit = Column(String(50), nullable=False)
    disposition = Column(String(20), nullable=False)
    note = Column(String(500), nullable=False)
    request_key = Column(String(128), nullable=False)
    actor_id = Column(String(50), ForeignKey('users.id'), nullable=False)
    created_at = Column(DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))
