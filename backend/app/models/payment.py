from sqlalchemy import BigInteger, Column, DateTime, ForeignKey, String, UniqueConstraint

from app.core.database import Base


class PaymentEvent(Base):
    __tablename__ = "payment_events"

    id = Column(String(128), primary_key=True)


class PaymentRefund(Base):
    __tablename__ = "payment_refunds"
    __table_args__ = (UniqueConstraint("order_id", "request_key", name="uq_payment_refund_request"),)

    id = Column(String(36), primary_key=True)
    order_id = Column(String(50), ForeignKey("orders.id"), nullable=False)
    request_key = Column(String(128), nullable=False)
    payment_id = Column(String(100), nullable=False)
    amount = Column(BigInteger, nullable=False)
    dispute_id = Column(String(50), ForeignKey("disputes.id"), index=True)
    status = Column(String(20), nullable=False)
    provider_id = Column(String(100), unique=True)
    checked_at = Column(DateTime(timezone=True), index=True)
    created_at = Column(DateTime(timezone=True))


class PaymentException(Base):
    __tablename__ = "payment_exceptions"

    event_id = Column(String(128), ForeignKey("payment_events.id"), primary_key=True)
    kind = Column(String(24), nullable=False)
    payment_id = Column(String(100), nullable=False, index=True)
    reference = Column(String(100), nullable=False)
    amount = Column(BigInteger, nullable=False)
    order_id = Column(String(50), ForeignKey("orders.id", ondelete="SET NULL"))
    created_at = Column(DateTime(timezone=True), nullable=False)
    checked_at = Column(DateTime(timezone=True))
    resolved_at = Column(DateTime(timezone=True), index=True)
