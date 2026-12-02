from datetime import datetime, timezone

from sqlalchemy import BigInteger, CheckConstraint, Column, DateTime, ForeignKey, Index, Integer, String, UniqueConstraint, text

from app.core.database import Base


def utcnow():
    return datetime.now(timezone.utc)


class SettlementTerms(Base):
    __tablename__ = "settlement_terms"

    order_id = Column(String(50), ForeignKey("orders.id"), primary_key=True)
    merchant_id = Column(String(50), ForeignKey("merchants.id"), nullable=False, index=True)
    gross_paise = Column(BigInteger, nullable=False)
    materials_paise = Column(BigInteger, nullable=False)
    freight_paise = Column(BigInteger, nullable=False)
    estimated_tax_paise = Column(BigInteger, nullable=False)
    driver_fare_paise = Column(BigInteger, nullable=False)
    commission_bps = Column(Integer, nullable=False)
    created_at = Column(DateTime(timezone=True), nullable=False, default=utcnow)


class SettlementEntry(Base):
    __tablename__ = "settlement_entries"
    __table_args__ = (
        Index("ix_settlement_entries_order_created", "order_id", "created_at"),
        Index("ix_settlement_entries_driver_created", "driver_id", "created_at"),
        Index("ix_settlement_entries_refund_id", "refund_id"),
        Index(
            "uq_settlement_refund_debit_reference", "reference", unique=True,
            sqlite_where=text("kind = 'refund_bank_debit'"), postgresql_where=text("kind = 'refund_bank_debit'"),
        ),
    )

    source_key = Column(String(155), primary_key=True)
    order_id = Column(String(50), ForeignKey("orders.id"), nullable=False)
    kind = Column(String(24), nullable=False)
    amount_paise = Column(BigInteger, nullable=False, default=0)
    vendor_paise = Column(BigInteger, nullable=False, default=0)
    driver_paise = Column(BigInteger, nullable=False, default=0)
    commission_paise = Column(BigInteger, nullable=False, default=0)
    driver_id = Column(String(50), ForeignKey("users.id"))
    refund_id = Column(String(36), ForeignKey("payment_refunds.id", name="fk_settlement_entries_refund"))
    reference = Column(String(128))
    actor_id = Column(String(50))
    created_at = Column(DateTime(timezone=True), nullable=False, default=utcnow)


class SettlementPayee(Base):
    __tablename__ = "settlement_payees"

    kind = Column(String(8), primary_key=True)
    party_id = Column(String(50), primary_key=True)
    account_last_four = Column(String(4), nullable=False)
    verification_reference = Column(String(128), nullable=False)
    verified_by = Column(String(50), nullable=False)
    verified_at = Column(DateTime(timezone=True), nullable=False, default=utcnow)


class SettlementPayout(Base):
    __tablename__ = "settlement_payouts"
    __table_args__ = (
        CheckConstraint("amount_paise > 0", name="ck_settlement_payout_positive"),
        UniqueConstraint("kind", "party_id", "request_key", name="uq_settlement_payout_request"),
        Index("ix_settlement_payout_party", "kind", "party_id", "created_at"),
    )

    id = Column(String(32), primary_key=True)
    kind = Column(String(8), nullable=False)
    party_id = Column(String(50), nullable=False)
    request_key = Column(String(128), nullable=False)
    amount_paise = Column(BigInteger, nullable=False)
    account_last_four = Column(String(4), nullable=False)
    verification_reference = Column(String(128), nullable=False)
    state = Column(String(12), nullable=False)
    requested_by = Column(String(50), nullable=False)
    approved_by = Column(String(50))
    paid_reference = Column(String(128), unique=True)
    created_at = Column(DateTime(timezone=True), nullable=False, default=utcnow)
    updated_at = Column(DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow)
