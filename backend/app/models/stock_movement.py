import uuid
from datetime import datetime, timezone

from sqlalchemy import Column, DateTime, ForeignKey, Index, Integer, String, UniqueConstraint, text

from app.core.database import Base


class StockMovement(Base):
    __tablename__ = 'stock_movements'
    __table_args__ = (
        UniqueConstraint('return_receipt_id', name='uq_stock_movement_return_receipt'),
        Index('uq_stock_movement_order_reservation', 'order_id', 'product_id', 'kind', unique=True,
              sqlite_where=text("order_id IS NOT NULL AND kind IN ('reserved', 'released')"),
              postgresql_where=text("order_id IS NOT NULL AND kind IN ('reserved', 'released')")),
        Index('ix_stock_movements_product_time', 'product_id', 'created_at', 'id'),
        Index('ix_stock_movements_merchant_time', 'merchant_id', 'created_at'),
    )

    id = Column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    product_id = Column(String(50), ForeignKey('products.id'), nullable=False)
    merchant_id = Column(String(50), ForeignKey('merchants.id'), nullable=True)
    order_id = Column(String(50), ForeignKey('orders.id'), nullable=True)
    return_receipt_id = Column(String(36), ForeignKey('return_receipts.id'), nullable=True)
    kind = Column(String(32), nullable=False)
    unit = Column(String(50), nullable=False)
    before_qty = Column(Integer, nullable=True)
    after_qty = Column(Integer, nullable=True)
    delta_qty = Column(Integer, nullable=True)
    reason = Column(String(500), nullable=True)
    actor_id = Column(String(50), nullable=True)
    actor_role = Column(String(20), nullable=True)
    created_at = Column(DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))
