from datetime import datetime, timezone
from sqlalchemy import Column, String, Text, Boolean, Integer, JSON, ForeignKey, DateTime
from app.core.database import Base


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class PlatformSetting(Base):
    """One admin-controlled platform setting. Stored so changes survive restarts."""
    __tablename__ = "platform_settings"

    key = Column(String(100), primary_key=True)
    value = Column(JSON, nullable=False)
    updated_at = Column(DateTime(timezone=True), default=_utcnow, onupdate=_utcnow)


class NotificationTemplate(Base):
    """SMS/email/WhatsApp copy the admin can edit."""
    __tablename__ = "notification_templates"

    template_id = Column(String(100), primary_key=True)
    name = Column(String(150), nullable=False)
    channel = Column(String(50), nullable=False)
    subject = Column(String(255), nullable=True)
    body_text = Column(Text, nullable=False)
    is_active = Column(Boolean, default=True, nullable=False)
    updated_at = Column(DateTime(timezone=True), default=_utcnow, onupdate=_utcnow)


class Dispute(Base):
    """A buyer's complaint about an order, resolved by an admin."""
    __tablename__ = "disputes"

    id = Column(String(50), primary_key=True, index=True)
    order_id = Column(String(50), ForeignKey("orders.id"), nullable=False, index=True)
    raised_by = Column(String(50), ForeignKey("users.id"), nullable=False, index=True)
    issue_type = Column(String(100), nullable=False)
    description = Column(Text, nullable=False)
    claimed_items = Column(JSON, nullable=True)

    # open -> under_investigation -> resolved_merchant_credit | resolved_refund | dismissed
    status = Column(String(40), default="open", nullable=False, index=True)
    resolution_notes = Column(Text, nullable=True)

    created_at = Column(DateTime(timezone=True), default=_utcnow)
    updated_at = Column(DateTime(timezone=True), default=_utcnow, onupdate=_utcnow)


class OtpCode(Base):
    """A one-time code waiting to be entered. Kept in the database so it survives restarts and multiple workers."""
    __tablename__ = "otp_codes"

    identifier = Column(String(100), primary_key=True)
    otp = Column(String(10), nullable=False)
    purpose = Column(String(50), nullable=False)
    expires_at = Column(DateTime(timezone=True), nullable=False, index=True)
    attempts = Column(Integer, default=0, nullable=False)
    extra = Column(JSON, default=dict)
