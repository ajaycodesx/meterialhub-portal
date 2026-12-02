from datetime import datetime, timezone

from sqlalchemy import Column, DateTime, ForeignKey, Index, String

from app.core.database import Base


class ProductPriceHistory(Base):
    """Observed base-price changes; promotional prices are tracked separately."""
    __tablename__ = 'product_price_history'
    __table_args__ = (Index('ix_product_price_history_product_time', 'product_id', 'observed_at'),)

    id = Column(String(50), primary_key=True)
    product_id = Column(String(50), ForeignKey('products.id'), nullable=False)
    price = Column(String(64), nullable=False)
    observation = Column(String(20), nullable=False)
    actor_id = Column(String(50), nullable=False)
    observed_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), nullable=False)
