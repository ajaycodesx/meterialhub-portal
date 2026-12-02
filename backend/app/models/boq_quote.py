from datetime import datetime, timezone
from sqlalchemy import BigInteger, Column, String, Float, ForeignKey, DateTime, JSON, LargeBinary
from app.core.database import Base


class BoqQuote(Base):
    __tablename__ = "boq_quotes"

    id = Column(String(50), primary_key=True, index=True)
    user_id = Column(String(50), ForeignKey("users.id"), nullable=False, index=True)
    project_name = Column(String(150), nullable=False)
    delivery_pincode = Column(String(10), nullable=False)
    site_address = Column(String(255), nullable=False)
    
    file_url = Column(String(255), nullable=True)
    raw_materials_text = Column(String(1000), nullable=True)
    parsed_items = Column(JSON, default=list)
    
    estimated_total = Column(Float, default=0.0)
    status = Column(String(50), default="under_review")
    accepted_bid_id = Column(String(32), nullable=True)
    
    created_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))


class BoqInvitation(Base):
    __tablename__ = "boq_invitations"

    quote_id = Column(String(50), ForeignKey("boq_quotes.id", ondelete="CASCADE"), primary_key=True)
    merchant_id = Column(String(50), ForeignKey("merchants.id", ondelete="CASCADE"), primary_key=True, index=True)


class BoqAttachment(Base):
    __tablename__ = "boq_attachments"

    quote_id = Column(String(50), ForeignKey("boq_quotes.id", ondelete="CASCADE"), primary_key=True)
    content = Column(LargeBinary, nullable=False)


class BoqBid(Base):
    __tablename__ = "boq_bids"

    id = Column(String(32), primary_key=True)
    quote_id = Column(String(50), ForeignKey("boq_quotes.id", ondelete="CASCADE"), nullable=False, index=True)
    merchant_id = Column(String(50), ForeignKey("merchants.id"), nullable=False)
    amount_paise = Column(BigInteger, nullable=False)
    notes = Column(String(1000), nullable=True)
    detailed_terms = Column(JSON(none_as_null=True), nullable=True)
    valid_until = Column(DateTime(timezone=True), nullable=True)
    created_at = Column(DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))
