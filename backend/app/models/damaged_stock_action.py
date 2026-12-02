import uuid
from datetime import datetime, timezone
from sqlalchemy import CheckConstraint, Column, DateTime, ForeignKey, Index, Integer, String, UniqueConstraint
from app.core.database import Base


class DamagedStockAction(Base):
    __tablename__ = 'damaged_stock_actions'
    __table_args__ = (
        UniqueConstraint('receipt_id', 'request_key', name='uq_damage_action_receipt_key'),
        UniqueConstraint('stock_movement_id', name='uq_damage_action_stock_movement'),
        CheckConstraint('quantity > 0 AND quantity <= 10000', name='ck_damage_action_quantity'),
        CheckConstraint("action IN ('restocked', 'disposed')", name='ck_damage_action_type'),
        Index('ix_damage_actions_receipt', 'receipt_id'),
    )
    id = Column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    receipt_id = Column(String(36), ForeignKey('return_receipts.id'), nullable=False)
    action = Column(String(20), nullable=False)
    quantity = Column(Integer, nullable=False)
    note = Column(String(500), nullable=False)
    request_key = Column(String(128), nullable=False)
    actor_id = Column(String(50), ForeignKey('users.id'), nullable=False)
    stock_movement_id = Column(String(36), ForeignKey('stock_movements.id'), nullable=True)
    created_at = Column(DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))
