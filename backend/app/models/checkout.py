from sqlalchemy import Column, ForeignKey, String

from app.core.database import Base


class CheckoutAttempt(Base):
    __tablename__ = "checkout_attempts"

    user_id = Column(String(50), ForeignKey("users.id"), primary_key=True)
    key = Column(String(128), primary_key=True)
    fingerprint = Column(String(64), nullable=False)
    order_id = Column(String(50), ForeignKey("orders.id"), nullable=True, unique=True)
