from datetime import datetime, timezone

from sqlalchemy import Column, DateTime, ForeignKey, Index, Integer, String
from app.core.database import Base


class PromotionHistory(Base):
    """Observed changes to promotion terms, including withdrawn and deleted offers."""
    __tablename__ = 'promotion_history'
    __table_args__ = (Index('ix_promotion_history_product_time', 'product_id', 'observed_at'),)
    id = Column(String(50), primary_key=True)
    deal_id = Column(String(50), nullable=False, index=True)
    product_id = Column(String(50), ForeignKey('products.id'), nullable=False)
    deal_rate = Column(String(64), nullable=False)
    min_quantity = Column(Integer, nullable=False)
    status = Column(String(20), nullable=False)
    expires_at = Column(DateTime(timezone=True), nullable=True)
    observation = Column(String(32), nullable=False)
    actor_id = Column(String(50), nullable=False)
    observed_at = Column(DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))
