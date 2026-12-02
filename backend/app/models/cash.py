from datetime import datetime, timezone

from sqlalchemy import BigInteger, CheckConstraint, Column, DateTime, ForeignKey, String, UniqueConstraint

from app.core.database import Base


class CashMovement(Base):
    __tablename__ = "cash_movements"
    __table_args__ = (
        CheckConstraint("amount_paise > 0", name="ck_cash_movement_positive_amount"),
        CheckConstraint("kind IN ('collection', 'remittance')", name="ck_cash_movement_kind"),
        UniqueConstraint("order_id", "kind", "request_key", name="uq_cash_movement_request"),
    )

    id = Column(String(32), primary_key=True)
    order_id = Column(String(50), ForeignKey("orders.id"), nullable=False, index=True)
    driver_id = Column(String(50), ForeignKey("users.id"), nullable=False, index=True)
    actor_id = Column(String(50), ForeignKey("users.id"), nullable=False)
    kind = Column(String(20), nullable=False)
    amount_paise = Column(BigInteger, nullable=False)
    request_key = Column(String(128), nullable=False)
    reference = Column(String(128), nullable=True)
    created_at = Column(DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))
