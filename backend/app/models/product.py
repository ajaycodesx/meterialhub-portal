from datetime import datetime, timezone
from sqlalchemy import CheckConstraint, Column, String, Float, Integer, ForeignKey, DateTime
from app.core.database import Base


class Product(Base):
    __tablename__ = "products"
    __table_args__ = (
        CheckConstraint('price >= 0.01 AND price <= 1000000000', name='ck_products_price_range'),
        CheckConstraint('stock_qty IS NULL OR (stock_qty >= 0 AND stock_qty <= 2147483647 AND stock_qty = CAST(stock_qty AS INTEGER))', name='ck_products_stock_range'),
        CheckConstraint('moq IS NULL OR (moq >= 1 AND moq <= 10000 AND moq = CAST(moq AS INTEGER))', name='ck_products_moq_range'),
        CheckConstraint('weight_kg IS NULL OR (weight_kg > 0 AND weight_kg <= 1.7976931348623157e308)', name='ck_products_weight_range'),
    )

    id = Column(String(50), primary_key=True, index=True)
    title = Column(String(200), nullable=False, index=True)
    category = Column(String(50), ForeignKey("categories.id"), nullable=False, index=True)
    brand = Column(String(100), nullable=False, index=True)
    price = Column(Float, nullable=False)
    unit = Column(String(50), nullable=False)
    moq = Column(Integer, default=1)
    weight_spec = Column(String(50), default="Standard")
    image = Column(String(255), nullable=False)
    
    grade = Column(String(50), nullable=True)
    gauge = Column(String(50), nullable=True)
    weight_kg = Column(Float, default=50.0)
    stock_qty = Column(Integer, default=500)
    merchant_id = Column(String(50), ForeignKey("merchants.id"), nullable=True)
    status = Column(String(20), default="approved", nullable=False, index=True)
    rejection_reason = Column(String(500), nullable=True)
    
    created_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))
